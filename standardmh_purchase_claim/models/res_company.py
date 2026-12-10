from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    claim_tolerance = fields.Float(
        string='Claim Tolerance (%)', default=0.5,
        help="A shortage up to this % of the expected quantity is not claimed from the supplier (the "
             "vendor's own tolerance, then the PO's, replace it)")
    claim_tolerance_quoted = fields.Boolean(
        string='Vendors Quote Their Tolerance',
        help="The vendor gives its claim tolerance % with its quotation (the supplier portal), copied "
             "to the purchase order")


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    claim_tolerance = fields.Float(related='company_id.claim_tolerance', readonly=False)
    claim_tolerance_quoted = fields.Boolean(related='company_id.claim_tolerance_quoted', readonly=False)
