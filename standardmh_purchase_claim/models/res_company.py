from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    claim_tolerance = fields.Float(
        string='Claim Tolerance (%)', default=0.5,
        help="A shortage up to this % of the expected quantity is not claimed from the supplier (the "
             "vendor's own tolerance, then the PO's, replace it)")


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    claim_tolerance = fields.Float(related='company_id.claim_tolerance', readonly=False)
