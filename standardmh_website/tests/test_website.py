import base64
import hashlib
import io
from unittest.mock import patch

from PIL import Image

from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestWebsite(HttpCase):
    """PRC-02 of the review of 4 Dec 2026: the portal shows StandardMH Group, not Odoo's sample
    footer and logo"""

    def test_footer_and_logo(self):
        company = self.env.ref('base.main_company')
        company.write({'email': 'info@standardmh.example.com', 'phone': '+880 2 5506 3300'})
        html = self.url_open('/', timeout=120).text  # the first page builds the assets
        for sample in ('555-555-5556', 'yourcompany', 'passionate people', 'Your Logo'):
            self.assertNotIn(sample, html)
        self.assertIn(company.email, html)
        self.assertIn('Become a Supplier', html)
        self.assertIn('Copyright', html)
        self.assertIn(company.name, html)

    def test_website_logo_follows_company(self):
        """The website shows the company's logo, changed with it; a logo set on the website stays"""
        company = self.env.ref('base.main_company')
        website = self.env['website'].search([('company_id', '=', company.id)], limit=1)
        first = b'<svg xmlns="http://www.w3.org/2000/svg" width="11" height="11"/>'
        second = b'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12"/>'
        company.logo = base64.b64encode(first).decode()
        self.assertEqual(bytes(website.logo), first)
        company.logo = base64.b64encode(second).decode()
        self.assertEqual(bytes(website.logo), second)
        own = b'<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13"/>'
        website.logo = base64.b64encode(own).decode()
        company.logo = base64.b64encode(first).decode()
        company._sg_setup_website()
        self.assertEqual(bytes(website.logo), own, "a logo of the website's own is kept")

    def test_old_carton_logo_replaced(self):
        """The carton logo of 20.0.1.0.0 leaves the company and the website at the update"""
        company = self.env.ref('base.main_company')
        website = self.env['website'].search([('company_id', '=', company.id)], limit=1)
        buffer = io.BytesIO()
        Image.new('RGB', (4, 4), (150, 100, 50)).save(buffer, 'PNG')
        old = buffer.getvalue()
        with patch('odoo.addons.standardmh_website.models.res_company.OLD_LOGO_SHA1',
                   hashlib.sha1(old).hexdigest()):
            company.with_context(sg_no_website_logo_sync=True).logo = base64.b64encode(old).decode()
            website.logo = base64.b64encode(old).decode()
            company._sg_setup_website()
        self.assertEqual(bytes(company.logo), bytes(company._get_logo()))
        self.assertEqual(bytes(website.logo), bytes(website._default_logo()))
