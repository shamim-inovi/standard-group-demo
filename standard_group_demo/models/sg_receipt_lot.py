from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import float_round


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    def _sg_without_lot(self):
        """The lines of products tracked by lot or serial number, with a quantity and no number"""
        return self.filtered(lambda l: l.product_id.tracking in ('lot', 'serial') and not l.lot_id
                             and not l.lot_name and l.uom_id.compare(l.quantity, 0) > 0)

    def _action_done(self):
        """Every way to validate a Gate Entry (button, batch, barcode, code) needs the lot numbers,
        whatever the lot options of its operation type"""
        lines = self._sg_without_lot().filtered('picking_id.sg_is_gate')
        if lines:
            raise UserError(self.env._(
                "Create the lot number before validating Gate Entry.\n%(products)s",
                products='\n'.join('- %s' % name for name in lines.product_id.mapped('display_name'))))
        return super()._action_done()


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _sg_lines_without_lot(self):
        """The receipt's lines Odoo would refuse at Validate: a product tracked by lot or serial
        number, a quantity, no number. Only where new numbers are created (a receipt; an
        import's Gate Entry): the next steps take the numbers of the step before."""
        lines = self.env['stock.move.line']
        for picking in self.picking_id:
            if not picking._sg_creates_lots() or picking.state in ('done', 'cancel'):
                continue
            moves = picking.move_ids.filtered(lambda m: m.state not in ('done', 'cancel'))
            if any(moves.mapped('picked')):  # Odoo then validates the picked moves only
                moves = moves.filtered('picked')
            lines |= (moves & self).move_line_ids._sg_without_lot()
        return lines

    def _sg_assign_new_lots(self, count):
        """New lot / serial numbers of the product's sequence (KPR-L-150-42-00001) on the move's lines
        without one: one number for all, or the quantity shared equally between `count` numbers"""
        self.ensure_one()
        lines = self._sg_lines_without_lot()
        if not lines:
            return
        product = self.product_id
        unit = product.uom_id
        total = sum(line.uom_id._compute_quantity(line.quantity, unit) for line in lines)
        if product.tracking == 'serial':
            count = int(float_round(total, precision_digits=0, rounding_method='UP'))
            quantities = [1.0] * count
        else:
            each = unit.round(total / count)
            quantities = [each] * (count - 1) + [unit.round(total - each * (count - 1))]
            if any(unit.compare(quantity, 0) <= 0 for quantity in quantities):
                raise UserError(self.env._("%(product)s: %(count)s lots are too many for %(qty)s %(unit)s.",
                                           product=product.display_name, count=count, qty=total, unit=unit.name))
        names = product._sg_next_lot_names(count, self.company_id)
        create_lots = self._can_create_lot() or self.picking_id.sg_is_gate
        if product.tracking == 'lot' and count == 1:
            numbers = {'lot_name': names[0]}
            if create_lots:
                self._create_lot_ids_from_move_line_vals([numbers], product.id, self.company_id.id)
            lines.write(numbers)
            return
        numbers = [{'lot_name': name, 'quantity': quantity} for name, quantity in zip(names, quantities)]
        if create_lots:
            self._create_lot_ids_from_move_line_vals(numbers, product.id, self.company_id.id)
        values = {**self._prepare_move_line_vals(), 'uom_id': unit.id, 'location_dest_id': lines[0].location_dest_id.id,
                  'picked': self.picked}
        self.move_line_ids = [Command.delete(line.id) for line in lines] \
            + [Command.create({**values, **number}) for number in numbers]


class ProductProduct(models.Model):
    _inherit = 'product.product'

    def _sg_lot_sequence_used(self):
        self.ensure_one()
        return (self.lot_sequence_id or self.env.ref('stock.sequence_production_lots')).sudo()

    def _sg_next_lot_names(self, count, company):
        """The next numbers of the product's lot sequence, without those already used"""
        self.ensure_one()
        sequence = self._sg_lot_sequence_used()
        Lot = self.env['stock.lot'].sudo()
        names = []
        while len(names) < count:
            name = sequence.next_by_id()
            if not Lot.search_count([('product_id', '=', self.id), ('name', '=', name),
                                     ('company_id', 'in', (False, company.id))], limit=1):
                names.append(name)
        return names


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    sg_lots_missing = fields.Boolean(compute='_compute_sg_lots_missing')

    def _sg_creates_lots(self):
        """New lot numbers are made here: a receipt, or an import's Gate Entry"""
        self.ensure_one()
        return self.picking_type_id.use_create_lots or self.sg_is_gate

    @api.depends('state', 'picking_type_id.use_create_lots', 'move_ids.picked', 'move_line_ids.lot_id',
                 'move_line_ids.lot_name', 'move_line_ids.quantity')
    def _compute_sg_lots_missing(self):
        for picking in self:
            picking.sg_lots_missing = bool(picking.move_ids._sg_lines_without_lot())

    def action_sg_assign_lots(self):
        """The dialog that makes the missing lot numbers (header button, and Validate)"""
        for picking in self:
            picking._sg_apply_checked_trucks()  # the quantities the trucks brought, before they are shared
        moves = self.move_ids._sg_lines_without_lot().move_id
        if not moves:
            raise UserError(self.env._("Every product tracked by lot has its lot number already."))
        wizard = self.env['sg.receipt.lot.wizard'].create({
            'picking_ids': [Command.set(self.ids)],
            'line_ids': [Command.create({'move_id': move.id}) for move in moves],
        })
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Create and Assign Lot Numbers"),
            'res_model': wizard._name,
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
            'context': {'sg_gate_lots': any(moves.picking_id.mapped('sg_is_gate'))},  # the dialog's message
        }

    def button_validate(self):
        """Lot numbers missing on a receipt: the dialog that makes them, instead of Odoo's error
        (You need to supply a Lot/Serial number)"""
        drafts = self.filtered(lambda p: p.state == 'draft' and p._sg_creates_lots()
                               and any(m.product_id.tracking in ('lot', 'serial') for m in p.move_ids))
        if drafts:
            # as Odoo's Validate does on a draft, to have its lines
            result = drafts.with_context(to_validate=True).action_confirm()
            if result is not True:
                return result
            for move in drafts.move_ids.filtered(lambda m: m.uom_id.is_zero(m.quantity)):
                move.quantity = move.product_uom_qty
        if self.move_ids._sg_lines_without_lot():
            return self.action_sg_assign_lots()
        return super().button_validate()


class SgReceiptLotWizard(models.TransientModel):
    _name = 'sg.receipt.lot.wizard'
    _description = 'Create and Assign Lot Numbers'

    picking_ids = fields.Many2many('stock.picking', string='Transfers', required=True)
    line_ids = fields.One2many('sg.receipt.lot.wizard.line', 'wizard_id')

    def _assign(self):
        self.ensure_one()
        for line in self.line_ids:
            line.move_id._sg_assign_new_lots(line.lot_count)

    def action_assign(self):
        """The numbers only: the transfer stays open, to check them or enter the real weights"""
        self._assign()
        return {'type': 'ir.actions.act_window_close'}

    def action_assign_and_validate(self):
        self._assign()
        return self.picking_ids.button_validate()


class SgReceiptLotWizardLine(models.TransientModel):
    _name = 'sg.receipt.lot.wizard.line'
    _description = 'Product to Give Lot Numbers'

    wizard_id = fields.Many2one('sg.receipt.lot.wizard', required=True, ondelete='cascade')
    move_id = fields.Many2one('stock.move', required=True, ondelete='cascade')
    product_id = fields.Many2one(related='move_id.product_id')
    tracking = fields.Selection(related='product_id.tracking')
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    quantity = fields.Float(compute='_compute_quantity', digits='Product Unit')
    lot_count = fields.Integer(
        string='Number of Lots', compute='_compute_lot_count', store=True, readonly=False,
        help="The quantity is shared equally between the lots: for paper, the number of reels (one lot per reel)")
    quantity_per_lot = fields.Float(string='Quantity per Lot', compute='_compute_quantity_per_lot', digits='Product Unit')
    first_lot = fields.Char(string='First Lot Number', compute='_compute_first_lot')

    @api.depends('move_id')
    def _compute_quantity(self):
        for line in self:
            line.quantity = sum(ml.uom_id._compute_quantity(ml.quantity, line.uom_id)
                                for ml in line.move_id._sg_lines_without_lot())

    @api.depends('move_id')
    def _compute_lot_count(self):
        for line in self:
            # an import: the reels counted on the trucks at the gate
            trucks = line.move_id.picking_id.sg_gate_truck_ids.line_ids.filtered(lambda l: l.product_id == line.product_id)
            line.lot_count = max(1, round(line.quantity)) if line.tracking == 'serial' \
                else max(1, sum(trucks.mapped('actual_reels')))

    @api.depends('quantity', 'lot_count')
    def _compute_quantity_per_lot(self):
        for line in self:
            line.quantity_per_lot = line.quantity / line.lot_count if line.lot_count > 0 else 0.0

    @api.depends('product_id')
    def _compute_first_lot(self):
        for line in self:
            sequence = line.product_id._sg_lot_sequence_used()
            line.first_lot = sequence.get_next_char(sequence.number_next_actual)

    @api.constrains('lot_count')
    def _check_lot_count(self):
        for line in self:
            if not 1 <= line.lot_count <= 5000:
                raise UserError(self.env._("%s: the number of lots is between 1 and 5,000.",
                                           line.product_id.display_name))
