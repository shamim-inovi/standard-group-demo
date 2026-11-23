from odoo import fields, models


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    carton_estimation_ids = fields.One2many('carton.estimation', 'lead_id', string="Carton Estimations")
    carton_estimation_count = fields.Integer(compute='_compute_carton_estimation_count')

    def _compute_carton_estimation_count(self):
        for lead in self:
            lead.carton_estimation_count = len(lead.carton_estimation_ids)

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

    def action_view_carton_estimations(self):
        self.ensure_one()
        action = self.env['ir.actions.actions']._for_xml_id('carton_estimation.carton_estimation_action')
        action['domain'] = [('lead_id', '=', self.id)]
        action['context'] = {'default_lead_id': self.id}
        return action
