from odoo.fields import Command
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestQuotedTolerance(HttpCase):
    """NEW-05: with "Vendors Quote Their Tolerance", the vendor gives its claim tolerance % on the
    portal quotation; it is copied to the quotation's PO"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.write({'claim_tolerance': 0.5, 'claim_tolerance_quoted': True})
        cls.category = cls.env['product.category'].create({'name': 'Tolerance Kraft'})
        cls.product = cls.env['product.product'].create({'name': 'Tolerance Liner', 'categ_id': cls.category.id,
                                                      'supplier_taxes_id': [Command.clear()]})
        cls.vendor = cls.env['res.partner'].create({
            'name': 'Tolerance Mill', 'email': 'tolmill@example.com', 'supplier_rank': 1, 'is_company': True,
            'product_category_id': cls.category.id, 'country_id': cls.company.country_id.id,
        })
        cls.vendor.with_company(cls.company).claim_tolerance = 0.8
        cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Tolerance Mill', 'login': 'tolmill_portal', 'password': 'tolmill_portal',
            'email': 'tolmill@example.com', 'partner_id': cls.vendor.id,
            'group_ids': [Command.set([cls.env.ref('base.group_portal').id])],
        })
        cls.rfp = cls.env['supplies.rfp'].create({
            'product_category_id': cls.category.id,
            'required_date': '2099-12-31',
            'product_line_ids': [Command.create({'product_id': cls.product.id, 'product_qty': 10})],
        })
        cls.rfp.write({'state': 'approved'})

    def _post(self, **extra):
        self.authenticate('tolmill_portal', 'tolmill_portal')
        url = '/my/supplies/%s' % self.rfp.rfp_number
        prefix = 'line-%s-' % self.rfp.product_line_ids.id
        self.url_open(url, data=dict({
            'csrf_token': self.csrf_token(), 'rfp_id': self.rfp.id,
            prefix + 'product_id': self.product.id, prefix + 'product_qty': 10, prefix + 'name': 'Liner',
            prefix + 'price_unit': 100, prefix + 'delivery_charge': 0, prefix + 'tax': 0,
            'date_planned': '2099-12-01', 'warrenty_period': 0, 'notes': 'Ex mill',
        }, **extra))
        quotation = self.rfp.rfq_ids
        self.assertEqual(len(quotation), 1)
        return quotation

    def test_form_prefilled_with_vendor_tolerance(self):
        self.authenticate('tolmill_portal', 'tolmill_portal')
        page = self.url_open('/my/supplies/%s' % self.rfp.rfp_number)
        self.assertEqual(page.status_code, 200)
        self.assertIn('id="claim_tolerance"', page.text)
        self.assertIn('value="0.8"', page.text, "the vendor's own tolerance")

    def test_quoted_tolerance_copied_to_po(self):
        quotation = self._post(claim_tolerance='1.5')
        self.assertEqual(quotation.claim_tolerance, 1.5)
        page = self.url_open('/my/supplies/rfq/%s' % quotation.name)
        self.assertEqual(page.status_code, 200)
        self.assertIn('Claim tolerance', page.text, "shown on the vendor's quotation page")

    def test_out_of_range_keeps_vendor_tolerance(self):
        quotation = self._post(claim_tolerance='150')
        self.assertEqual(quotation.claim_tolerance, 0.8, "not a %: the vendor's own tolerance")

    def test_setting_off(self):
        self.company.claim_tolerance_quoted = False
        self.authenticate('tolmill_portal', 'tolmill_portal')
        page = self.url_open('/my/supplies/%s' % self.rfp.rfp_number)
        self.assertNotIn('id="claim_tolerance"', page.text)
        quotation = self._post(claim_tolerance='3')
        self.assertEqual(quotation.claim_tolerance, 0.8, "not quoted: the vendor's own tolerance")
