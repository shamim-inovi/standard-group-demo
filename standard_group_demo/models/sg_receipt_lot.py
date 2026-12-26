from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import float_round

MAX_LOTS = 5000


def _qty(value):
    """500.0 -> '500', 1234.5 -> '1,234.5'"""
    return '{:,.4f}'.format(value).rstrip('0').rstrip('.')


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

    def _sg_split_equally(self, total, count):
        """`total` of the product between `count` lots, the rounding on the last one"""
        unit = self.product_id.uom_id
        each = unit.round(total / count)
        return [each] * (count - 1) + [unit.round(total - each * (count - 1))]

    def _sg_assign_new_lots(self, count, quantities=None):
        """New lot / serial numbers of the product's sequence (KPR-L-150-42-00001) on the move's lines
        without one: one number for all, or the quantity shared between `count` numbers, equally
        or as the `quantities` given (the weight of each reel)"""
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
            quantities = quantities or self._sg_split_equally(total, count)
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

    def _sg_check_goods_arrived(self):
        """A Gate Entry whose trucks, all checked, brought nothing: there is nothing to number nor to
        receive, whatever else Validate would say"""
        for picking in self.filtered(lambda p: p.sg_is_gate and p.state not in ('done', 'cancel') and p.sg_gate_truck_ids.line_ids):
            if all(move.uom_id.is_zero(move.quantity) for move in picking.move_ids if move.state != 'cancel'):
                raise UserError(self.env._(
                    "Nothing arrived on the truck (%(trucks)s), so there is nothing to receive on %(gate)s.\n"
                    "If the goods did arrive, open the Trucks tab, click Check Again and enter the received quantity. "
                    "Otherwise leave the Gate Entry open until they come.",
                    trucks=', '.join(picking.sg_gate_truck_ids.mapped('name')), gate=picking.name))

    def action_sg_assign_lots(self):
        """The dialog that makes the missing lot numbers (header button, and Validate)"""
        for picking in self:
            picking._sg_apply_checked_trucks()  # the quantities the trucks brought, before they are shared
        moves = self.move_ids._sg_lines_without_lot().move_id
        if not moves:
            self._sg_check_goods_arrived()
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
            for picking in self:
                picking._sg_apply_checked_trucks()
            self._sg_check_goods_arrived()
            if self.move_ids._sg_lines_without_lot():  # none left when the trucks brought none of the product
                return self.action_sg_assign_lots()
        return super().button_validate()


class SgReceiptLotWizard(models.TransientModel):
    _name = 'sg.receipt.lot.wizard'
    _description = 'Create and Assign Lot Numbers'

    picking_ids = fields.Many2many('stock.picking', string='Transfers', required=True)
    line_ids = fields.One2many('sg.receipt.lot.wizard.line', 'wizard_id')
    reel_ids = fields.One2many(
        'sg.receipt.lot.wizard.reel', 'wizard_id', string='Weight of Each Reel',
        compute='_compute_reel_ids', store=True, readonly=False)
    weight_warning = fields.Text(compute='_compute_weight_warning')

    @api.depends('line_ids.lot_count', 'line_ids.move_id')
    def _compute_reel_ids(self):
        """At a Gate Entry, a line per lot to give its weight: the equal split, made again when the
        number of lots changes (the weights entered stay otherwise)"""
        for wizard in self:
            commands = []
            for line in wizard.line_ids:
                reels = wizard.reel_ids.filtered(lambda r, move=line.move_id: r.move_id == move)
                count = line.lot_count if line._weighed() and 1 <= line.lot_count <= MAX_LOTS else 0
                if len(reels) == count:
                    continue
                commands += [Command.delete(reel.id) for reel in reels]
                commands += [Command.create({'move_id': line.move_id.id, 'number': number, 'weight': weight})
                             for number, weight in enumerate(
                                 line.move_id._sg_split_equally(line.quantity, count) if count else [], start=1)]
            wizard.reel_ids = commands

    @api.depends('reel_ids.weight', 'line_ids.quantity')
    def _compute_weight_warning(self):
        for wizard in self:
            wizard.weight_warning = '\n'.join(wizard._weight_problems()) or False

    def _weight_problems(self):
        """The products whose reels do not weigh what the transfer received, or a reel nothing"""
        self.ensure_one()
        problems = []
        for line in self.line_ids.filtered(lambda l: l._weighed()):
            unit, product = line.uom_id, line.product_id.display_name
            weights = self.reel_ids.filtered(lambda r, move=line.move_id: r.move_id == move).mapped('weight')
            if any(unit.compare(weight, 0) <= 0 for weight in weights):
                problems.append(self.env._("%s: every reel needs its weight.", product))
            difference = unit.round(sum(weights) - line.quantity)
            if unit.compare(difference, 0):
                problems.append(self.env._(
                    "%(product)s: the reels weigh %(total)s %(unit)s in total, %(quantity)s %(unit)s received "
                    "(%(difference)s %(unit)s).", product=product, total=_qty(sum(weights)), unit=unit.name,
                    quantity=_qty(line.quantity), difference='%s%s' % ('+' if difference > 0 else '', _qty(difference))))
        return problems

    def _assign(self):
        self.ensure_one()
        if problems := self._weight_problems():
            raise UserError(self.env._("The weight of the reels must match the received quantity.\n%s",
                                       '\n'.join(problems)))
        for line in self.line_ids:
            if line._weighed():
                reels = self.reel_ids.filtered(lambda r, move=line.move_id: r.move_id == move).sorted('number')
                line.move_id._sg_assign_new_lots(len(reels), [line.uom_id.round(reel.weight) for reel in reels])
            else:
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

    def _weighed(self):
        """The lots of a Gate Entry are given their weight one by one"""
        self.ensure_one()
        return self.tracking == 'lot' and self.move_id.picking_id.sg_is_gate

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
            if not 1 <= line.lot_count <= MAX_LOTS:
                raise UserError(self.env._("%s: the number of lots is between 1 and 5,000.",
                                           line.product_id.display_name))


class SgReceiptLotWizardReel(models.TransientModel):
    _name = 'sg.receipt.lot.wizard.reel'
    _description = 'Weight of a Reel'
    _order = 'move_id, number'

    wizard_id = fields.Many2one('sg.receipt.lot.wizard', required=True, ondelete='cascade')
    move_id = fields.Many2one('stock.move', required=True, ondelete='cascade')
    product_id = fields.Many2one(related='move_id.product_id')
    number = fields.Integer(string='Reel')
    weight = fields.Float(digits='Product Unit')
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
