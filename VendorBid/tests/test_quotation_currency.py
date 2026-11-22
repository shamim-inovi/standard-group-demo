from odoo.fields import Command
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestQuotationCurrency(HttpCase):
    """A vendor quotes in its own currency (or another one offered on the portal); quotations in
    different currencies compare in the company's (Comparative Statement, system score)"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        own = cls.company.currency_id
        # a foreign currency worth 122 of the company's
        cls.foreign = cls.env.ref('base.EUR') if own != cls.env.ref('base.EUR') else cls.env.ref('base.USD')
        cls.foreign.active = True
        cls.env['res.currency.rate'].search([('currency_id', '=', cls.foreign.id)]).unlink()
        cls.env['res.currency.rate'].create({
            'currency_id': cls.foreign.id, 'company_id': cls.company.id, 'name': '2020-01-01', 'rate': 1 / 122,
        })
        cls.category = cls.env['product.category'].create({'name': 'Kraft Paper'})
        cls.product = cls.env['product.product'].create({'name': 'Liner', 'categ_id': cls.category.id,
                                                      'supplier_taxes_id': [Command.clear()]})
        cls.importer = cls.env['res.partner'].create({
            'name': 'Huaxin', 'email': 'huaxin@example.com', 'supplier_rank': 1,
            'product_category_id': cls.category.id, 'property_purchase_currency_id': cls.foreign.id,
        })
        cls.local = cls.env['res.partner'].create({
            'name': 'Local Mill', 'email': 'mill@example.com', 'supplier_rank': 1,
            'product_category_id': cls.category.id,
        })
        cls.importer_user = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Huaxin', 'login': 'huaxin_portal', 'password': 'huaxin_portal', 'email': 'huaxin@example.com',
            'partner_id': cls.importer.id, 'group_ids': [Command.set([cls.env.ref('base.group_portal').id])],
        })
        cls.rfp = cls.env['supplies.rfp'].create({
            'product_category_id': cls.category.id,
            'required_date': '2099-12-31',
            'product_line_ids': [Command.create({'product_id': cls.product.id, 'product_qty': 10})],
        })
        cls.rfp.write({'state': 'approved'})

    def _quotation(self, partner, currency, price):
        return self.env['purchase.order'].create({
            'partner_id': partner.id, 'rfp_id': self.rfp.id, 'currency_id': currency.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_qty': 10, 'price_unit': price})],
        })

    def test_vendor_currency(self):
        PO = self.env['purchase.order']
        currencies, default = PO._vendor_quotation_currencies(self.importer)
        self.assertEqual(default, self.foreign, "the vendor's own currency")
        self.assertIn(self.company.currency_id, currencies)
        self.assertEqual(PO._vendor_quotation_currencies(self.local)[1], self.company.currency_id)

    def test_portal_quotation_in_vendor_currency(self):
        self.authenticate('huaxin_portal', 'huaxin_portal')
        url = '/my/supplies/%s' % self.rfp.rfp_number
        page = self.url_open(url)
        self.assertEqual(page.status_code, 200)
        self.assertIn('id="vendorbid_currency"', page.text, "the currency dropdown")
        line = self.rfp.product_line_ids
        prefix = 'line-%s-' % line.id
        self.url_open(url, data={
            'csrf_token': self.csrf_token(), 'rfp_id': self.rfp.id, 'currency_id': self.foreign.id,
            prefix + 'product_id': self.product.id, prefix + 'product_qty': 10, prefix + 'name': 'Liner',
            prefix + 'price_unit': 0.9, prefix + 'delivery_charge': 0, prefix + 'tax': 0,
            'date_planned': '2099-12-01', 'warrenty_period': 0, 'notes': 'CIF Chattogram',
        })
        quotation = self.rfp.rfq_ids
        self.assertEqual(len(quotation), 1)
        self.assertEqual(quotation.currency_id, self.foreign)
        self.assertAlmostEqual(quotation.amount_total, 9.0)

    def test_compare_in_company_currency(self):
        own = self.company.currency_id
        local = self._quotation(self.local, own, 100.0)  # 1,000
        imported = self._quotation(self.importer, self.foreign, 0.9)  # 9 x 122 = 1,098
        cs = (local | imported)._get_comparative_statement()
        self.assertTrue(cs['mixed_currencies'])
        self.assertEqual([v['order'] for v in cs['vendors']], [local, imported], "L1: the lowest in the company's currency")
        self.assertAlmostEqual(cs['vendors'][1]['grand_total'], 9.0)
        self.assertAlmostEqual(cs['vendors'][1]['grand_total_cc'], 1098.0, places=1)
        self.assertAlmostEqual(cs['vendors'][1]['rate'], 122.0, places=2)
        local_cell, imported_cell = cs['rows'][0]['cells']
        self.assertTrue(local_cell['lowest'])
        self.assertFalse(imported_cell['lowest'], "0.9 is not lower than 100: 109.8 in the company's currency")
        self.assertEqual(imported_cell['currency'], self.foreign)
        # the system score compares prices in the company's currency too
        self.assertGreater(local.system_score, imported.system_score - 0.001)
        # the report renders
        html = self.env['ir.actions.report']._render_qweb_html(
            'VendorBid.action_report_comparative_statement', (local | imported).ids)[0]
        self.assertIn(b'Grand total in', html)
