from odoo import models


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    def action_open_carton_estimation(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Carton Estimation"),
            'res_model': 'carton.estimation.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_lead_id': self.id},
        }
