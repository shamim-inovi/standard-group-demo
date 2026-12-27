from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, tagged

from .test_price_margin import TestPriceMargin as Common


@tagged('post_install', '-at_install')
class TestPricelistMargin(Common):

    test_update = test_from_templates = test_margin_label = test_margin_range = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.regular = cls.env['product.pricelist'].create({
            'name': 'Regular', 'currency_id': cls.env.company.currency_id.id,
            'item_ids': [Command.create({'applied_on': '0_product_variant', 'product_tmpl_id': cls.template.id,
                                         'product_id': cls.v3.id, 'compute_price': 'fixed', 'fixed_price': 28.0})]})

    def _open(self, products, pricelist, margin, model='product.product'):
        form = Form(self.env['product.pricelist.margin.wizard'].with_context(active_model=model, active_ids=products.ids))
        form.pricelist_id = pricelist
        form.margin_percent = margin
        return form

    def _price(self, product, pricelist, quantity=1.0):
        return pricelist._get_product_price(product, quantity)

    def test_update_and_add(self):
        """There: updated, no second rule; not there: added, for the variant; then all updated"""
        rule = self.regular.item_ids
        sales_prices = (self.v3 | self.v5 | self.single).mapped('lst_price')
        form = self._open(self.v3 | self.v5 | self.single | self.no_cost, self.regular, 20.0)
        self.assertEqual((form.product_count, form.update_count, form.add_count, form.no_cost_count), (4, 1, 2, 1))
        self.assertFalse(form.wider_count or form.special_count)
        action = form.save().action_apply()
        self.assertEqual(action['params']['type'], 'warning', "one without a cost")
        self.assertIn('1 prices updated, 2 added', action['params']['message'])
        self.assertAlmostEqual(rule.fixed_price, 30.98)  # 24.78 / 0.8
        self.assertEqual(len(self.regular.item_ids), 3)
        for product, price in ((self.v3, 30.98), (self.v5, 50.0), (self.single, 100.0)):
            self.assertAlmostEqual(self._price(product, self.regular), price)
        self.assertEqual(self.regular.item_ids.mapped('applied_on'), ['0_product_variant'] * 3)
        self.assertEqual((self.v3 | self.v5 | self.single).mapped('lst_price'), sales_prices, "the Sales Prices stay")
        # again, another margin
        form = self._open(self.v3 | self.v5, self.regular, 10.0)
        self.assertEqual((form.update_count, form.add_count), (2, 0))
        self.assertEqual(form.save().action_apply()['params']['type'], 'success')
        self.assertEqual(len(self.regular.item_ids), 3)
        self.assertAlmostEqual(self._price(self.v5, self.regular), 44.44)
        self.assertAlmostEqual(self._price(self.single, self.regular), 100.0, msg="not selected")

    def test_other_pricelists_stay(self):
        other = self.regular.copy()
        self._open(self.v3, self.regular, 50.0).save().action_apply()
        self.assertAlmostEqual(self._price(self.v3, self.regular), 49.56)
        self.assertAlmostEqual(self._price(self.v3, other), 28.0)

    def test_from_templates(self):
        """Products selected: all their variants"""
        form = self._open(self.template, self.regular, 20.0, model='product.template')
        self.assertEqual((form.update_count, form.add_count), (1, 1))
        form.save().action_apply()
        self.assertAlmostEqual(self._price(self.v5, self.regular), 50.0)

    def test_product_rule(self):
        """A rule on a product with a single variant is its price: updated. With several variants it is
        the others' too: a price of its own is added"""
        self.regular.item_ids = [
            Command.create({'applied_on': '1_product', 'product_tmpl_id': self.single.product_tmpl_id.id,
                            'compute_price': 'fixed', 'fixed_price': 90.0}),
            Command.create({'applied_on': '1_product', 'product_tmpl_id': self.template.id,
                            'compute_price': 'fixed', 'fixed_price': 33.0})]
        form = self._open(self.single | self.v5, self.regular, 20.0)
        self.assertEqual((form.update_count, form.add_count, form.wider_count), (1, 1, 1))
        form.save().action_apply()
        self.assertEqual(len(self.regular.item_ids), 4)
        self.assertAlmostEqual(self._price(self.single, self.regular), 100.0)
        self.assertAlmostEqual(self._price(self.v5, self.regular), 50.0)

    def test_special_rules_stay(self):
        """The prices for a larger quantity or a period stay, and are told"""
        self.regular.item_ids = [
            Command.create({'applied_on': '0_product_variant', 'product_tmpl_id': self.template.id,
                            'product_id': self.v3.id, 'compute_price': 'fixed', 'fixed_price': 26.0, 'min_quantity': 500}),
            Command.create({'applied_on': '0_product_variant', 'product_tmpl_id': self.template.id,
                            'product_id': self.v5.id, 'compute_price': 'fixed', 'fixed_price': 39.0,
                            'date_start': '2020-01-01', 'date_end': '2020-02-01'})]
        form = self._open(self.v3 | self.v5, self.regular, 20.0)
        self.assertEqual((form.update_count, form.add_count, form.special_count), (1, 1, 2))
        form.save().action_apply()
        self.assertAlmostEqual(self._price(self.v3, self.regular), 30.98)
        self.assertAlmostEqual(self._price(self.v3, self.regular, 500), 26.0)
        self.assertAlmostEqual(self._price(self.v5, self.regular), 50.0)
        self.assertEqual(len(self.regular.item_ids), 4)

    def test_discount_pricelist(self):
        """A pricelist that is a discount on the regular one: told, the fixed price wins for the products
        chosen, the discount stays for the others. A discount on the variant itself becomes the price"""
        special = self.env['product.pricelist'].create({
            'name': 'Special', 'currency_id': self.regular.currency_id.id, 'item_ids': [Command.create({
                'applied_on': '3_global', 'compute_price': 'discount', 'base': 'pricelist',
                'base_pricelist_id': self.regular.id, 'price_discount': 5})]})
        self.assertAlmostEqual(self._price(self.v3, special), 26.6)
        form = self._open(self.v5, special, 20.0)
        self.assertEqual((form.add_count, form.wider_count), (1, 1))
        form.save().action_apply()
        self.assertAlmostEqual(self._price(self.v5, special), 50.0)
        self.assertAlmostEqual(self._price(self.v3, special), 26.6)
        rule = special.item_ids.filtered('product_id')
        rule.write({'compute_price': 'discount', 'price_discount': 10})
        form = self._open(self.v5, special, 50.0)
        self.assertEqual((form.update_count, form.wider_count), (1, 0))
        form.save().action_apply()
        self.assertEqual((rule.compute_price, rule.price_discount), ('fixed', 0.0))
        self.assertAlmostEqual(self._price(self.v5, special), 80.0)

    def test_currency(self):
        """The price in the pricelist's currency"""
        company = self.env.company
        foreign = self.env['res.currency'].create({'name': 'XFC', 'symbol': 'X', 'rounding': 0.01})
        self.env['res.currency.rate'].search([('currency_id', '=', company.currency_id.id)]).unlink()
        self.env['res.currency.rate'].create({'currency_id': foreign.id, 'company_id': company.id,
                                              'name': '2026-01-01', 'rate': 0.01})
        usd = self.env['product.pricelist'].create({'name': 'Export', 'currency_id': foreign.id})
        self.v5.standard_price = 118.01
        self._open(self.v5, usd, 30.0).save().action_apply()
        self.assertAlmostEqual(usd.item_ids.fixed_price, 1.69)  # 168.59 at 100

    def test_refused(self):
        with self.assertRaises(ValidationError):
            self._open(self.v5, self.regular, 100.0).save()
        with self.assertRaises(UserError):
            self._open(self.no_cost, self.regular, 20.0).save().action_apply()
        user = self.env['res.users'].create({'name': 'Seller', 'login': 'pricelist_seller', 'group_ids': [
            Command.set([self.env.ref('base.group_user').id, self.env.ref('sales_team.group_sale_salesman').id])]})
        with self.assertRaises(AccessError):
            self.env['product.pricelist.margin.wizard'].with_user(user).create({
                'product_ids': [Command.set(self.v5.ids)], 'pricelist_id': self.regular.id})

    def test_as_sales_manager(self):
        user = self.env['res.users'].create({'name': 'Manager', 'login': 'pricelist_manager', 'group_ids': [
            Command.set([self.env.ref('base.group_user').id, self.env.ref('sales_team.group_sale_manager').id])]})
        form = Form(self.env['product.pricelist.margin.wizard'].with_user(user).with_context(
            active_model='product.product', active_ids=self.v5.ids))
        form.pricelist_id = self.regular
        form.margin_percent = 20.0
        form.save().action_apply()
        self.assertAlmostEqual(self._price(self.v5, self.regular), 50.0)
        actions = self.env['ir.actions.actions'].with_user(user).get_bindings('product.product').get('action', [])
        self.assertIn('Update Pricelist', [a['name'] for a in actions])
