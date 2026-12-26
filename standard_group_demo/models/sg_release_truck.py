from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class StockPicking(models.Model):
    """The Customs Release & Dispatch waits for the number of the truck that takes the goods:
    Validate opens a dialog that asks for it, and puts it in the truck manifest"""
    _inherit = 'stock.picking'

    def _sg_truck_missing(self):
        self.ensure_one()
        return self.sg_is_release and self.state not in ('done', 'cancel') \
            and not any((truck.name or '').strip() for truck in self.sg_truck_ids)

    def _sg_check_truck(self):
        missing = self.filtered(lambda p: p._sg_truck_missing())
        if missing:
            raise UserError(self.env._("Enter the truck number before validating Customs Release & Dispatch (%s).",
                                       ', '.join(missing.mapped('name'))))

    def _action_done(self):
        self._sg_check_truck()  # every way to validate
        return super()._action_done()

    def button_validate(self):
        """One Customs Release & Dispatch: the dialog that asks for the truck; several: the message"""
        if len(self) == 1 and self._sg_truck_missing():
            return self._sg_open_truck_wizard()
        self._sg_check_truck()
        return super().button_validate()

    def _sg_truck_goods(self):
        """The goods of the transfer for its truck: per product, in the product's unit, the
        quantity it moves (the demand when none is set yet)"""
        self.ensure_one()
        goods = {}
        for move in self.move_ids.filtered(lambda m: m.state not in ('done', 'cancel')):
            qty = move.product_uom_qty if move.uom_id.is_zero(move.quantity) else move.quantity
            product = move.product_id
            goods[product] = goods.get(product, 0.0) + move.uom_id._compute_quantity(qty, product.uom_id)
        return goods

    def _sg_open_truck_wizard(self):
        self.ensure_one()
        wizard = self.env['sg.release.truck.wizard'].create({
            'picking_id': self.id,
            'line_ids': [Command.create({'product_id': product.id, 'qty': qty})
                         for product, qty in self._sg_truck_goods().items()],
        })
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Truck: %s", self.name),
            'res_model': wizard._name,
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }


class SgReleaseTruckWizard(models.TransientModel):
    """The truck's form, before the truck exists: nothing is kept on Cancel"""
    _name = 'sg.release.truck.wizard'
    _description = 'Customs Release & Dispatch: Truck'

    picking_id = fields.Many2one('stock.picking', required=True, readonly=True, ondelete='cascade')
    truck_number = fields.Char()  # required in the view: the dialog opens without it
    driver_name = fields.Char()
    driver_phone = fields.Char()
    challan_no = fields.Char(string='C&F Challan No.')
    transport_partner_id = fields.Many2one(
        'res.partner', string='Transport Agency',
        domain=lambda self: self.env['sg.import.truck']._transport_partner_domain())
    currency_id = fields.Many2one(related='picking_id.company_id.currency_id')
    transport_charge = fields.Monetary(
        string='Transport Charge', compute='_compute_transport_charge', store=True, readonly=False)
    line_ids = fields.One2many('sg.release.truck.wizard.line', 'wizard_id', string='Goods')

    @api.depends('transport_partner_id')
    def _compute_transport_charge(self):
        """The agency's price, as on the truck"""
        for wizard in self:
            truck = self.env['sg.import.truck'].new({
                'picking_id': wizard.picking_id.id, 'transport_partner_id': wizard.transport_partner_id.id,
                'transport_charge': wizard.transport_charge})
            truck._compute_transport_charge()
            wizard.transport_charge = truck.transport_charge

    def _save(self):
        """The truck, in the transfer's truck manifest"""
        self.ensure_one()
        number = (self.truck_number or '').strip()
        if not number:
            raise UserError(self.env._("Enter the truck number."))
        if negative := self.line_ids.filtered(lambda l: l.qty < 0 or l.reels < 0):
            raise UserError(self.env._("%s: the quantity and the reels cannot be negative.",
                                       negative[0].product_id.display_name))
        self.picking_id.sg_truck_ids = [Command.create({
            'name': number,
            'driver_name': self.driver_name,
            'driver_mobile': self.driver_phone,
            'challan_no': self.challan_no,
            'transport_partner_id': self.transport_partner_id.id,
            'transport_charge': self.transport_charge,
            'line_ids': [Command.create({'product_id': line.product_id.id, 'qty': line.qty, 'reels': line.reels})
                         for line in self.line_ids if line.product_id and not line.uom_id.is_zero(line.qty)],
        })]

    def action_save(self):
        self._save()
        return {'type': 'ir.actions.act_window_close'}

    def action_validate(self):
        self._save()
        return self.picking_id.button_validate()


class SgReleaseTruckWizardLine(models.TransientModel):
    _name = 'sg.release.truck.wizard.line'
    _description = 'Goods on the Truck'

    wizard_id = fields.Many2one('sg.release.truck.wizard', required=True, ondelete='cascade')
    product_ids_allowed = fields.Many2many('product.product', compute='_compute_product_ids_allowed')
    product_id = fields.Many2one('product.product')
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    qty = fields.Float(string='Quantity', digits='Product Unit')
    reels = fields.Integer(string='Reels / Packages', help="The number of lots the Gate Entry creates")

    @api.depends('wizard_id.picking_id')
    def _compute_product_ids_allowed(self):
        for line in self:
            line.product_ids_allowed = line.wizard_id.picking_id.move_ids.product_id
