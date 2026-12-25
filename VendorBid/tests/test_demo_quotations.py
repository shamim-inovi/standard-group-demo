from odoo import fields
from odoo.fields import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestDemoQuotations(TransactionCase):
    """Demo Quotations (demo mode): prices within 4 % of the vendor's own quotation on the
    requisition, else of the cost, else of 1,200 USD; all different, one below the vendor's.
    A company in BDT, vendors quoting in USD or BDT, in tons or kg"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usd = cls.env.ref('base.USD')
        cls.bdt = cls.env.ref('base.BDT')
        (cls.usd | cls.bdt).active = True
        cls.company = cls.env['res.company'].create({
            'name': 'Demo Prices BD', 'currency_id': cls.bdt.id, 'country_id': cls.env.ref('base.bd').id,
            'vb_demo_mode': True})
        cls.env['res.currency.rate'].create({
            'currency_id': cls.usd.id, 'company_id': cls.company.id, 'name': '2020-01-01', 'rate': 1 / 122})
        cls.env.user.company_ids = [Command.link(cls.company.id)]
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=cls.company.ids))
        groups = cls.env.ref('VendorBid.group_supplies_reviewer') | cls.env.ref('purchase.group_purchase_user')
        cls.officer = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Officer', 'login': 'dq_officer', 'email': 'dq_officer@example.com',
            'company_id': cls.company.id, 'company_ids': [Command.set(cls.company.ids)],
            'group_ids': [Command.set(groups.ids)]})
        cls.ton, cls.kg = cls.env.ref('uom.product_uom_ton'), cls.env.ref('uom.product_uom_kgm')
        cls.category = cls.env['product.category'].create({'name': 'Kraft Paper DQ'})
        cls.product, cls.other_product = cls.env['product.product'].create([
            {'name': name, 'categ_id': cls.category.id, 'uom_id': cls.kg.id, 'supplier_taxes_id': [Command.clear()]}
            for name in ('Kraft Paper Reel', 'Fluting Reel')])
        cls.importer, cls.local = cls.env['res.partner'].create([
            {'name': 'Real Mill CN', 'supplier_rank': 1, 'product_category_id': cls.category.id,
             'country_id': cls.env.ref('base.cn').id, 'property_purchase_currency_id': cls.usd.id},
            {'name': 'Real Mill BD', 'supplier_rank': 1, 'product_category_id': cls.category.id,
             'country_id': cls.env.ref('base.bd').id}])
        # a price list far from the market: not used any more
        cls.env['product.supplierinfo'].create({
            'product_tmpl_id': cls.product.product_tmpl_id.id, 'partner_id': cls.importer.id, 'price': 540,
            'currency_id': cls.usd.id, 'uom_id': cls.ton.id})

    def _requisition(self, uom=None, products=None):
        rfp = self.env['supplies.rfp'].with_user(self.officer).with_company(self.company).create({
            'product_category_id': self.category.id, 'required_date': '2099-12-31',
            'product_line_ids': [
                Command.create({'product_id': product.id, 'product_qty': 20, 'product_uom': (uom or self.ton).id})
                for product in products or self.product]})
        rfp = rfp.with_env(self.env)
        rfp.state = 'approved'
        return rfp

    def _quote(self, rfp, vendor, currency, price, uom=None, incoterm='CIF', product=None, **vals):
        return self.env['purchase.order'].create({
            'partner_id': vendor.id, 'rfp_id': rfp.id, 'currency_id': currency.id,
            'incoterm_id': self.env['account.incoterms'].search([('code', '=', incoterm)], limit=1).id,
            'order_line': [Command.create({
                'product_id': (product or self.product).id, 'product_qty': 20, 'price_unit': price,
                'uom_id': (uom or self.ton).id})],
            **vals})

    def _click(self, rfp):
        before = rfp.rfq_ids
        rfp.with_user(self.officer).with_company(self.company).action_vb_demo_quotations()
        rfp.invalidate_recordset(['rfq_ids'])
        orders = rfp.rfq_ids - before
        self.assertEqual(len(orders), 5)
        self.assertTrue(all(orders.mapped('vb_is_demo')))
        return orders

    def _prices(self, orders, currency, product=None):
        """The products' unit prices as quoted, brought to that currency"""
        today = fields.Date.today()
        lines = orders.order_line.filtered(lambda l: not l.vb_charge_type and l.product_id == (product or self.product))
        self.assertEqual(len(lines), len(orders))
        return [l.currency_id._convert(l.price_unit, currency, self.company, today, round=False) for l in lines]

    def _check(self, prices, reference):
        for price in prices:
            self.assertGreaterEqual(price, reference * 0.9599)
            self.assertLessEqual(price, reference * 1.0401)
        ordered = sorted(prices)
        for low, high in zip(ordered, ordered[1:]):
            self.assertGreater(high - low, reference * 0.0004, "a different price each")
        self.assertLess(ordered[0], reference * 0.986, "one clearly below the reference")

    def test_real_quotation_usd(self):
        for _i in range(8):  # random: several requisitions
            rfp = self._requisition()
            real = self._quote(rfp, self.importer, self.usd, 1200)
            self.assertTrue(real.is_l1)
            orders = self._click(rfp)
            self._check(self._prices(orders, self.usd), 1200)
            self.assertIn(self.usd, orders.currency_id)
            self.assertFalse(real.is_l1, "accepting the real supplier asks why not the lowest")
            self.assertTrue(any(orders.mapped('is_l1')))

    def test_real_quotation_bdt_per_kg(self):
        """Quoted in BDT per kg on a requisition in tons: 146.4 BDT/kg = 1,200 USD/t"""
        rfp = self._requisition()
        self._quote(rfp, self.local, self.bdt, 146.4, uom=self.kg, incoterm='DAP')
        orders = self._click(rfp)
        self._check(self._prices(orders, self.bdt), 146400)
        self._check(self._prices(orders, self.usd), 1200)

    def test_requisition_in_kg(self):
        """USD per kg: 1.2, the prices keep enough decimals to differ"""
        rfp = self._requisition(uom=self.kg)
        self._quote(rfp, self.importer, self.usd, 1200)
        self._check(self._prices(self._click(rfp), self.usd), 1.2)

    def test_cost_then_fallback(self):
        rfp = self._requisition()
        self._check(self._prices(self._click(rfp), self.usd), 1200)
        self.product.with_company(self.company).standard_price = 110  # BDT per kg
        rfp = self._requisition()
        self._check(self._prices(self._click(rfp), self.bdt), 110000)

    def test_which_quotations_count(self):
        """Not a cancelled one, nor a vendor's draft, nor the demo ones; the lowest of several"""
        rfp = self._requisition()
        self._quote(rfp, self.importer, self.usd, 300).button_cancel()
        self._quote(rfp, self.importer, self.usd, 400, vb_vendor_confirmed=False)
        self._quote(rfp, self.importer, self.usd, 1000)
        self._quote(rfp, self.local, self.bdt, 115900)  # 950 USD
        first = self._click(rfp)
        self._check(self._prices(first, self.usd), 950)
        second = self._click(rfp)
        self._check(self._prices(second, self.usd), 950)
        self._check(self._prices(first | second, self.usd), 950)

    def test_several_products(self):
        """Each product from its own reference: a quotation for one, the cost for the other"""
        self.other_product.with_company(self.company).standard_price = 70
        rfp = self._requisition(products=self.product | self.other_product)
        self._quote(rfp, self.importer, self.usd, 1200)
        orders = self._click(rfp)
        self._check(self._prices(orders, self.usd), 1200)
        self._check(self._prices(orders, self.bdt, self.other_product), 70000)
