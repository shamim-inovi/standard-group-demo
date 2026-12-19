from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    po_approval_enabled = fields.Boolean(related='company_id.po_approval_enabled', readonly=False)
    lc_maturity_reminder_days = fields.Integer(related='company_id.lc_maturity_reminder_days', readonly=False)
    lc_margin_percent = fields.Float(related='company_id.lc_margin_percent', readonly=False)

    def action_open_po_approval_steps(self):
        return self.env['ir.actions.act_window']._for_xml_id('standardmh_import_lc.action_po_approval_steps')

    def action_open_lc_approval_steps(self):
        return self.env['ir.actions.act_window']._for_xml_id('standardmh_import_lc.action_lc_approval_steps')
