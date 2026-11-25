from odoo import fields, models


class BondLimitWarningWizard(models.TransientModel):
    _name = 'bond.limit.warning.wizard'
    _description = 'Bond License Limit Warning'

    order_ids = fields.Many2many('purchase.order', string='Purchase Orders')
    line_ids = fields.One2many('bond.limit.warning.line', 'wizard_id', string='Over the Balance')

    def action_confirm(self):
        """Confirm anyway: logged in each order's chatter"""
        self.ensure_one()
        for order in self.line_ids.order_id:
            issues = [line._as_issue() for line in self.line_ids.filtered(lambda l: l.order_id == order)]
            order._bond_log_confirmation(issues)
        return self.order_ids.with_context(bond_limit_confirmed=True).button_confirm()


class BondLimitWarningLine(models.TransientModel):
    _name = 'bond.limit.warning.line'
    _description = 'Bond License Limit Warning Line'

    wizard_id = fields.Many2one('bond.limit.warning.wizard', required=True, ondelete='cascade')
    order_id = fields.Many2one('purchase.order', string='Purchase Order')
    item_id = fields.Many2one('bond.license.line', string='Item')
    license_id = fields.Many2one(related='item_id.license_id', string='License')
    uom_id = fields.Many2one(related='item_id.uom_id', string='Unit')
    permitted_qty = fields.Float(string='Permitted', digits='Product Unit')
    used_qty = fields.Float(string='Used', digits='Product Unit')
    committed_qty = fields.Float(string='Committed', digits='Product Unit')
    order_qty = fields.Float(string='This Order', digits='Product Unit')
    shortfall_qty = fields.Float(string='Shortfall', digits='Product Unit')

    def _as_issue(self):
        self.ensure_one()
        return {
            'item_id': self.item_id.id, 'permitted_qty': self.permitted_qty, 'used_qty': self.used_qty,
            'committed_qty': self.committed_qty, 'order_qty': self.order_qty, 'shortfall_qty': self.shortfall_qty,
        }
