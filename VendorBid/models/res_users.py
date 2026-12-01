from odoo import fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    cs_signature = fields.Binary(
        string='Signature', attachment=True, copy=False, user_writeable=True,
        help="Your handwritten signature (draw or upload it): signed on the documents you prepare or "
             "approve, such as the Comparative Statement")
