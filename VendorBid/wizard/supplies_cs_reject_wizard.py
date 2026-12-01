from odoo import fields, models


class SuppliesCsRejectWizard(models.TransientModel):
    _name = 'supplies.cs.reject.wizard'
    _description = 'Reject a Comparative Statement'

    cs_id = fields.Many2one('supplies.cs', required=True)
    reason = fields.Text(required=True)

    def action_reject(self):
        self.ensure_one()
        self.cs_id._reject(self.reason)
        return {'type': 'ir.actions.act_window_close'}
