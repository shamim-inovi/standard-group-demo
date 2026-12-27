from odoo.exceptions import ValidationError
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
        cls.no_cost = cls.env['product.product'].create({'name': 'Free sample', 'list_price': 5.0})

    def _wizard(self, products, margin=20.0, model='product.product'):
        ctx = {'active_model': model, 'active_ids': products.ids}
        with Form(self.env['product.price.margin.wizard'].with_context(**ctx)) as form:
            form.margin_percent = margin
        return form.record

    def test_update(self):
        wizard = self._wizard(self.single | self.v3 | self.v5 | self.no_cost)
        self.assertEqual((wizard.product_count, wizard.no_cost_count), (4, 1))
        action = wizard.action_apply()
        self.assertEqual(action['params']['type'], 'warning', "one product without a cost")
        self.assertAlmostEqual(self.single.lst_price, 100.0)
        self.assertAlmostEqual(self.single.list_price, 100.0, msg="one variant: the product's Sales Price too")
        self.assertAlmostEqual(self.v3.lst_price, 30.98, msg="each variant its own Sales Price")
        self.assertAlmostEqual(self.v5.lst_price, 50.0)
        self.assertAlmostEqual(self.template.list_price, 28.0, msg="the template's Sales Price stays")
        self.assertEqual(self.no_cost.lst_price, 0.0, "no cost: Sales Price 0")
        # the variant's Sales Price is what a quotation charges (no pricelist rule)
        pricelist = self.env['product.pricelist'].create(
            {'name': 'Company currency', 'currency_id': self.env.company.currency_id.id})
        order = self.env['sale.order'].create({
            'partner_id': self.env['res.partner'].create({'name': 'Apex'}).id,
            'pricelist_id': pricelist.id,
            'order_line': [Command.create({'product_id': self.v5.id})],
        })
        self.assertAlmostEqual(order.order_line.price_unit, 50.0)
        # again: the new margin replaces the price
        self._wizard(self.v3 | self.v5, margin=10.0).action_apply()
        self.assertAlmostEqual(self.v5.lst_price, 44.44)
        self.assertAlmostEqual(self.v3.lst_price, 27.53)

    def test_from_templates(self):
        wizard = self._wizard(self.template, model='product.template')
        self.assertEqual(wizard.product_ids, self.v3 | self.v5)

    def test_margin_label(self):
        """The % is the share of the Sales Price: a margin, not a markup"""
        self.v5.standard_price = 118.01
        wizard = self._wizard(self.v5, margin=30.0)
        self.assertEqual(wizard._fields['margin_percent'].string, "Margin %")
        self.assertNotIn('markup', wizard.get_view(view_type='form')['arch'].lower())
        wizard.action_apply()
        self.assertAlmostEqual(self.v5.lst_price, 168.59)  # 118.01 / 0.7

    def test_margin_range(self):
        with self.assertRaises(ValidationError):
            self.env['product.price.margin.wizard'].create({'product_ids': [Command.set(self.single.ids)], 'margin_percent': 100})
        with self.assertRaises(ValidationError):
            self.env['product.price.margin.wizard'].create({'product_ids': [Command.set(self.single.ids)], 'margin_percent': 0})
