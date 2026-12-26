from odoo import fields, models


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    carton_estimation_ids = fields.One2many('carton.estimation', 'lead_id', string="Carton Estimations")
    carton_estimation_count = fields.Integer(compute='_compute_carton_estimation_count')

    def _compute_carton_estimation_count(self):
        for lead in self:
            lead.carton_estimation_count = len(lead.carton_estimation_ids)

    def message_post(self, **kwargs):
        """The estimation emailed to the customer (Send to Customer): logged on the estimation too"""
        message = super().message_post(**kwargs)
        estimation = self.env['carton.estimation'].browse(self.env.context.get('carton_estimation_sent_id')).exists()
        if estimation and estimation.lead_id == self and not message.subtype_id.internal:
            estimation._log_sent_email(message)
        return message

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
