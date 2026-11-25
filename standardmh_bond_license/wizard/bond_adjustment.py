from odoo import api, fields, models
from odoo.exceptions import UserError


class BondAdjustmentWizard(models.TransientModel):
    """A manager's entry in the ledger: the opening balance (used before going live) or an
    adjustment (+ uses more, - gives back), with a reason"""
    _name = 'bond.adjustment.wizard'
    _description = 'Bond License Adjustment'

    license_id = fields.Many2one('bond.license', required=True)
    line_id = fields.Many2one('bond.license.line', string='Item', required=True,
                              domain="[('license_id', '=', license_id)]")
    uom_id = fields.Many2one(related='line_id.uom_id')
    type = fields.Selection([('opening', 'Opening Balance'), ('adjustment', 'Adjustment')],
                            required=True, default='adjustment')
    date = fields.Date(required=True, default=fields.Date.context_today)
    qty = fields.Float(string='Quantity', digits='Product Unit', required=True,
                       help="In the license unit. Opening: the quantity already used. Adjustment: + uses "
                            "more of the license, - gives some back.")
    reason = fields.Text()

    @api.onchange('license_id')
    def _onchange_license_id(self):
        if self.line_id.license_id != self.license_id:
            self.line_id = self.license_id.line_ids[:1]

    def action_apply(self):
        self.ensure_one()
        if self.type == 'opening' and self.qty < 0:
            raise UserError(self.env._("An opening balance is a quantity already used: it cannot be negative."))
        self.env['bond.license.deduction'].create({
            'line_id': self.line_id.id,
            'type': self.type,
            'date': self.date,
            'qty': self.qty,
            'reason': self.reason,
        })
        self.license_id.message_post(body=self.env._(
            "%(type)s on %(item)s: %(qty)s %(uom)s. %(reason)s",
            type=dict(self._fields['type'].selection)[self.type], item=self.line_id.name,
            qty=self.qty, uom=self.uom_id.name, reason=self.reason or ''))
        return {'type': 'ir.actions.act_window_close'}
