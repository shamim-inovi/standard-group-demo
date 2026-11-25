from odoo import api, fields, models
from odoo.exceptions import UserError


class BondStatementWizard(models.TransientModel):
    _name = 'bond.statement.wizard'
    _description = 'Bond License Balance Statement'

    license_id = fields.Many2one('bond.license', required=True)
    date_from = fields.Date(string='From', required=True)
    date_to = fields.Date(string='To', required=True)

    @api.onchange('license_id')
    def _onchange_license_id(self):
        if self.license_id:
            self.date_from = self.license_id.date_start
            self.date_to = min(self.license_id.date_end, fields.Date.context_today(self))

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        license = self.env['bond.license'].browse(values.get('license_id'))
        if license:
            values.setdefault('date_from', license.date_start)
            values.setdefault('date_to', min(license.date_end, fields.Date.context_today(self)))
        return values

    def action_print(self):
        self.ensure_one()
        if self.date_to < self.date_from:
            raise UserError(self.env._("The period ends before it starts."))
        return self.env.ref('standardmh_bond_license.action_report_bond_statement').report_action(
            self.license_id, data={'date_from': fields.Date.to_string(self.date_from),
                                   'date_to': fields.Date.to_string(self.date_to)})
