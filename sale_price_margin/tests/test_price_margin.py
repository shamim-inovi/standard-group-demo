from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPriceMargin(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.single = cls.env['product.product'].create({'name': 'Starch', 'standard_price': 80.0, 'list_price': 1.0})
        attribute = cls.env['product.attribute'].create({
            'name': 'Ply',
            'value_ids': [Command.create({'name': '3 Ply'}), Command.create({'name': '5 Ply'})],
        })
        cls.template = cls.env['product.template'].create({
            'name': 'Box',
            'list_price': 28.0,
            'attribute_line_ids': [Command.create({'attribute_id': attribute.id, 'value_ids': [Command.set(attribute.value_ids.ids)]})],
        })
        cls.v3, cls.v5 = cls.template.product_variant_ids
        cls.v3.standard_price = 24.78
        cls.v5.standard_price = 40.0
        cls.pricelist = cls.env['product.pricelist'].create({
            'name': 'Price List',
            'currency_id': cls.env.company.currency_id.id,
            'item_ids': [Command.create({'applied_on': '0_product_variant', 'product_tmpl_id': cls.template.id,
                                         'product_id': cls.v3.id, 'compute_price': 'fixed', 'fixed_price': 28.0})],
        })
        cls.no_cost = cls.env['product.product'].create({'name': 'Free sample', 'list_price': 5.0})

    def _wizard(self, products, margin=50.0, model='product.product'):
        ctx = {'active_model': model, 'active_ids': products.ids}
        with Form(self.env['product.price.margin.wizard'].with_context(**ctx)) as form:
            form.margin_percent = margin
            if form.has_variants:
                form.pricelist_id = self.pricelist
        return form.record

    def _price(self, product):
        return self.pricelist._get_product_price(product, 1.0)

    def test_update(self):
        wizard = self._wizard(self.single | self.v3 | self.v5 | self.no_cost)
        self.assertEqual((wizard.single_count, wizard.variant_count, wizard.no_cost_count), (2, 2, 1))
        action = wizard.action_apply()
        self.assertEqual(action['params']['type'], 'warning', "one product skipped: no cost")
        self.assertAlmostEqual(self.single.lst_price, 120.0, msg="single variant: its Sales Price")
        self.assertAlmostEqual(self._price(self.v3), 37.17, msg="variant: the pricelist's rule, updated")
        self.assertAlmostEqual(self._price(self.v5), 60.0, msg="variant: a new rule")
        self.assertAlmostEqual(self.template.list_price, 28.0, msg="the shared Sales Price stays")
        self.assertAlmostEqual(self.no_cost.lst_price, 5.0)
        self.assertEqual(len(self.pricelist.item_ids), 2)
        # again: the same rules, updated
        self._wizard(self.v3 | self.v5, margin=10.0).action_apply()
        self.assertEqual(len(self.pricelist.item_ids), 2)
        self.assertAlmostEqual(self._price(self.v5), 44.0)

    def test_from_templates(self):
        wizard = self._wizard(self.template, model='product.template')
        self.assertEqual(wizard.product_ids, self.v3 | self.v5)

    def test_margin_range(self):
        with self.assertRaises(ValidationError):
            self.env['product.price.margin.wizard'].create({'product_ids': [Command.set(self.single.ids)], 'margin_percent': 150})
        with self.assertRaises(ValidationError):
            self.env['product.price.margin.wizard'].create({'product_ids': [Command.set(self.single.ids)], 'margin_percent': 0})

    def test_variants_need_pricelist(self):
        wizard = self.env['product.price.margin.wizard'].create({
            'product_ids': [Command.set(self.v3.ids)], 'margin_percent': 20, 'pricelist_id': False})
        with self.assertRaises(UserError):
            wizard.action_apply()
