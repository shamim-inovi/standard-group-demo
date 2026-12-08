import base64

from odoo.tests import HttpCase, tagged
from odoo.tools import file_open


@tagged('post_install', '-at_install')
class TestWebsite(HttpCase):
    """PRC-02 of the review of 4 Dec 2026: the portal shows StandardMH Group, not Odoo's sample
    footer and logo"""

    def test_footer_and_logo(self):
        company = self.env.ref('base.main_company')
        html = self.url_open('/', timeout=120).text  # the first page builds the assets
        for sample in ('555-555-5556', 'yourcompany', 'passionate people', 'Your Logo'):
            self.assertNotIn(sample, html)
        self.assertIn(company.email, html)
        self.assertIn('Become a Supplier', html)
        self.assertIn('Copyright', html)
        self.assertIn(company.name, html)

        with file_open('standardmh_website/static/img/standardmh_logo.png', 'rb') as f:
            logo = f.read()
        self.assertEqual(bytes(company.logo), logo)
        website = self.env['website'].search([('company_id', '=', company.id)], limit=1)
        self.assertEqual(bytes(website.logo), logo)

    def test_uploaded_logo_kept(self):
        company = self.env.ref('base.main_company')
        other = company._get_logo()
        company._sg_setup_website()  # already the StandardMH logo: unchanged
        company.logo = other.to_base64()
        company._sg_setup_website()  # Odoo's sample: replaced
        self.assertNotEqual(bytes(company.logo), bytes(other))
        website = self.env['website'].search([('company_id', '=', company.id)], limit=1)
        own = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'
        website.logo = base64.b64encode(own).decode()
        company._sg_setup_website()  # a logo of its own: kept
        self.assertEqual(bytes(website.logo), own)
