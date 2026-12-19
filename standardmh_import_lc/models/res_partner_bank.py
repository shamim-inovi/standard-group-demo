from odoo import fields, models


class ResPartnerBank(models.Model):
    _inherit = 'res.partner.bank'

    lc_email = fields.Char(
        string='LC Desk Email',
        help="The bank's trade services (import LC) email address: Submit to Bank sends the LC application "
             "there, with its documents")
