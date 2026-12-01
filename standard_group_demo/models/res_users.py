import base64

from odoo import api, models
from odoo.tools.misc import file_open

# the procurement team's signatures (VendorBid's Comparative Statement), in static/img/signatures
DEMO_SIGNATURES = {
    'standard_group_demo.pkg_user_procurement_officer': 'tanvir.png',
    'standard_group_demo.pkg_user_procurement_manager': 'farhana.png',
    'standard_group_demo.pkg_user_procurement_head': 'shahidul.png',
}


class ResUsers(models.Model):
    _inherit = 'res.users'

    @api.model
    def _pkg_set_demo_signatures(self):
        """The demo users' signatures, for those with none yet: a signature drawn in Odoo is kept"""
        for xmlid, filename in DEMO_SIGNATURES.items():
            user = self.env.ref(xmlid, raise_if_not_found=False)
            if not user or user.sudo().cs_signature:
                continue
            with file_open(f'standard_group_demo/static/img/signatures/{filename}', 'rb') as image:
                user.sudo().cs_signature = base64.b64encode(image.read()).decode()
