import base64

from odoo import models
from odoo.tools import file_open


class ResCompany(models.Model):
    _inherit = 'res.company'

    def _sg_setup_website(self):
        """Every update (views/website_templates.xml): the StandardMH Group logo on the company
        (its documents, the portal) and on its websites, only while they show Odoo's sample logo
        ("Your Logo") or none: a logo uploaded since stays."""
        with file_open('standardmh_website/static/img/standardmh_logo.png', 'rb') as f:
            logo_b64 = base64.b64encode(f.read()).decode()
        for company in self.sudo():
            if not company.logo or bytes(company.logo) == bytes(company._get_logo()):
                company.logo = logo_b64
            for website in self.env['website'].sudo().search([('company_id', '=', company.id)]):
                if not website.logo or bytes(website.logo) == bytes(website._default_logo()):
                    website.logo = logo_b64
