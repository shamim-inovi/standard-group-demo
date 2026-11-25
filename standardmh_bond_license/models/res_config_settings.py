from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    bond_limit_action = fields.Selection(related='company_id.bond_limit_action', readonly=False)
    bond_responsible_id = fields.Many2one(related='company_id.bond_responsible_id', readonly=False)
