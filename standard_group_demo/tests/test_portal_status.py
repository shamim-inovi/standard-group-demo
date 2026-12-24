from odoo.fields import Command
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestPortalPoStatus(HttpCase):
    """The supplier's PO page: status cards (order, PI, LC, delivery, payment, claims)"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.po_approval_enabled = False
        cls.vendor = cls.env['res.partner'].create({
            'name': 'Status Mill', 'email': 'statusmill@example.com', 'supplier_rank': 1, 'is_company': True,
            'country_id': cls.company.country_id.id,
        })
        cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Status Mill', 'login': 'statusmill', 'password': 'statusmill', 'email': 'statusmill@example.com',
            'partner_id': cls.vendor.id, 'group_ids': [Command.set([cls.env.ref('base.group_portal').id])],
        })
        cls.product = cls.env['product.product'].create({'name': 'Status Liner', 'type': 'consu',
                                                      'supplier_taxes_id': [Command.clear()]})

    def _order(self, **vals):
        return self.env['purchase.order'].create(dict({
            'partner_id': self.vendor.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_qty': 10, 'price_unit': 100})],
        }, **vals))

    def _cards(self, order):
        return {c['title']: c for c in order._sg_portal_status_cards()}

    def test_rfq_only_order_card(self):
        cards = self._cards(self._order())
        self.assertEqual(list(cards), ['Order'])
        self.assertEqual(cards['Order']['value'], 'Request for Quotation')

    def test_confirmed_lc_order(self):
        order = self._order(lc_type='usance', lc_tenor_days=90)
        order.button_confirm()
        cards = self._cards(order)
        self.assertEqual(list(cards), ['Order', 'Proforma Invoice', 'Import LC', 'Delivery', 'Payment', 'Claims'])
        self.assertEqual(cards['Order']['value'], 'Confirmed')
        self.assertEqual(cards['Proforma Invoice']['tone'], 'warning', "the PI is needed for the LC")
        self.assertEqual(cards['Import LC']['value'], 'Not opened yet')
        self.assertEqual(cards['Delivery']['progress'], 0)
        self.assertEqual(cards['Payment']['value'], 'Not billed yet')
        self.assertEqual(cards['Claims']['value'], 'None')

        # half received
        order.picking_ids.move_ids.quantity = 5
        order.picking_ids.move_ids.picked = True
        order.picking_ids.with_context(skip_backorder=True, cancel_backorder=False).button_validate()
        self.assertEqual(self._cards(order)['Delivery']['progress'], 50)

        # the supplier's page shows them, the action asked first
        self.authenticate('statusmill', 'statusmill')
        page = self.url_open('/my/purchase/%s' % order.id)
        self.assertEqual(page.status_code, 200)
        self.assertIn('o_sg_po_status', page.text)
        self.assertIn('Action needed', page.text)
        # each status is a tag in its card's colour
        for tone in ('success', 'warning', 'secondary', 'info'):
            self.assertIn('badge text-bg-%s o_sg_po_tag' % tone, page.text)
        self.assertIn('upload your Proforma Invoice', page.text)

    def test_local_order_without_lc(self):
        order = self._order()
        order.button_confirm()
        cards = self._cards(order)
        self.assertNotIn('Import LC', cards)
        self.assertEqual(cards['Proforma Invoice']['tone'], 'secondary', "no LC: the PI is not asked for")
        self.assertFalse([c for c in cards.values() if c['tone'] == 'warning'])
