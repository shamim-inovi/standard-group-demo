from odoo import api, fields, models
from odoo.exceptions import ValidationError


class BondLicenseDeduction(models.Model):
    """The ledger of a bond license: one line per stock movement (receipt +, vendor return -),
    plus the opening balance and the managers' adjustments"""
    _name = 'bond.license.deduction'
    _description = 'Bond License Deduction'
    _order = 'date desc, id desc'

    line_id = fields.Many2one('bond.license.line', string='Item', required=True, ondelete='restrict', index=True)
    license_id = fields.Many2one(related='line_id.license_id', store=True, index=True)
    company_id = fields.Many2one(related='line_id.company_id', store=True, index=True)
    date = fields.Date(required=True, default=fields.Date.context_today, index=True)
    type = fields.Selection([
        ('opening', 'Opening'),
        ('receipt', 'Receipt'),
        ('return', 'Vendor Return'),
        ('adjustment', 'Adjustment'),
    ], required=True, index=True)
    product_id = fields.Many2one('product.product', string='Product')
    qty = fields.Float(string='Quantity', digits='Product Unit', required=True,
                       help="In the license unit; negative for returns")
    uom_id = fields.Many2one(related='line_id.uom_id', string='License Unit')
    qty_product_uom = fields.Float(string='Quantity (Product Unit)', digits='Product Unit')
    product_uom_id = fields.Many2one('uom.uom', string='Product Unit')
    move_id = fields.Many2one('stock.move', string='Stock Move', index='btree_not_null', ondelete='restrict')
    picking_id = fields.Many2one('stock.picking', string='Transfer', index='btree_not_null')
    purchase_id = fields.Many2one('purchase.order', string='Purchase Order', index='btree_not_null')
    reason = fields.Text()

    # idempotency: a stock move is deducted once
    _move_uniq = models.UniqueIndex(
        "(move_id) WHERE move_id IS NOT NULL", "This stock move is already deducted from a bond license.")
    _opening_uniq = models.UniqueIndex(
        "(line_id) WHERE type = 'opening'", "An item has one opening balance only.")

    @api.depends('license_id', 'line_id', 'type')
    def _compute_display_name(self):
        types = dict(self._fields['type'].selection)
        for deduction in self:
            deduction.display_name = "%s / %s: %s" % (
                deduction.license_id.name, deduction.line_id.name, types.get(deduction.type))

    @api.constrains('type', 'reason', 'move_id')
    def _check_type(self):
        for deduction in self:
            if deduction.type == 'adjustment' and not (deduction.reason or '').strip():
                raise ValidationError(self.env._("An adjustment needs a reason."))
            if deduction.type in ('receipt', 'return') and not deduction.move_id:
                raise ValidationError(self.env._("A receipt or a return deduction comes from a stock move."))

    @api.model_create_multi
    def create(self, vals_list):
        deductions = super().create(vals_list)
        deductions.line_id._check_low_balance()
        return deductions

    def write(self, vals):
        result = super().write(vals)
        if 'qty' in vals or 'line_id' in vals:
            self.line_id._check_low_balance()
        return result
