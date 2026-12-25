from datetime import date, timedelta

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import HttpCase, TransactionCase, tagged

from .common import customs_documents, lc_accepted


class ShipmentCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        cls.env.company.po_approval_enabled = False
        cls.vendor = ref('standard_group_demo.pkg_vendor_cn_huaxin')
        cls.gate = ref('standard_group_demo.pkg_picking_type_import_gate')
        cls.release = ref('standard_group_demo.pkg_picking_type_import_release')
        kg = ref('uom.product_uom_kgm')
        category = cls.env['product.category'].create({'name': 'Reels (shipment test)', 'property_cost_method': 'fifo'})
        cls.reel = cls.env['product.product'].with_context(default_uom_id=kg.id).create({
            'name': 'Reel (shipment test)', 'is_storable': True, 'tracking': 'lot', 'lot_code': 'TST',
            'categ_id': category.id, 'supplier_taxes_id': [Command.clear()]})
        cls.currency = cls.env.company.currency_id

    def _order(self, qty=20000, price=70, **vals):
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id, 'currency_id': self.currency.id,
            'sg_cf_agent_id': self.env.ref('standard_group_demo.pkg_vendor_halishahar_cnf').id,
            'order_line': [Command.create({'product_id': self.reel.id, 'product_qty': qty, 'price_unit': price})], **vals})
        order._sg_set_receipt_type()
        order.with_context(bond_limit_no_wizard=True).button_confirm()
        return order

    def _done(self, picking):
        customs_documents(picking)
        for move in picking.move_ids:
            move.picked = True
        picking._action_done()
        return picking

    def _next(self, picking):
        return picking.move_ids.move_dest_ids.picking_id.filtered(lambda p: p.state not in ('done', 'cancel'))

    def _to(self, picking, picking_type):
        while picking.picking_type_id != picking_type:
            picking = self._next(self._done(picking))
        return picking

    def _quants(self):
        self.env['stock.quant']._unlink_zero_quants()
        return self.env['stock.quant'].search([
            ('product_id', '=', self.reel.id), ('location_id.usage', 'in', ('internal', 'transit')), ('quantity', '!=', 0)])


@tagged('post_install', '-at_install')
class TestShipment(ShipmentCommon):
    """The supplier's Mark as Shipped and the lot numbers made at the Gate Entry"""

    def _lots(self, gate):
        gate.sg_gate_truck_ids.action_check()
        action = gate.button_validate()
        self.assertEqual(action['res_model'], 'sg.receipt.lot.wizard')
        return self.env['sg.receipt.lot.wizard'].browse(action['res_id'])

    def _delivery(self, order):
        return next(c for c in order._sg_portal_status_cards() if c['title'] == 'Delivery')

    def test_lots_at_the_gate(self):
        self.assertFalse(self.env.ref('standard_group_demo.pkg_product_paper_reel').lot_valuated)
        order = self._order()
        order._sg_supplier_shipped(date.today(), 'B/L 77', self.vendor)
        ship = order.picking_ids
        self.assertEqual((ship.state, ship.sg_shipped_date), ('done', date.today()))
        self.assertFalse(ship.move_line_ids.lot_id)
        self.assertAlmostEqual(self.reel.total_value, 1400000, msg="valued on its way")
        self.assertEqual((self._delivery(order)['value'], self._delivery(order)['progress']), ('Shipped', 0))
        with self.assertRaises(UserError):
            order._sg_supplier_shipped(date.today(), '', self.vendor)

        gate = self._to(self._next(ship), self.gate)
        wizard = self._lots(gate)
        self.assertEqual(wizard.line_ids.quantity, 20000)
        wizard.line_ids.lot_count = 8
        wizard.action_assign_and_validate()
        lots = gate.move_line_ids.lot_id
        self.assertEqual((gate.state, len(lots)), ('done', 8))
        self.assertTrue(all(name.startswith('TST') for name in lots.mapped('name')))
        quants = self._quants()
        self.assertEqual(quants.location_id, gate.location_dest_id, "nothing left on the way")
        self.assertEqual(sorted(quants.mapped('quantity')), [2500] * 8)
        self.assertEqual(self._delivery(order)['value'], 'Received')
        qc = self._next(gate)
        self.assertEqual(qc.move_line_ids.lot_id, lots, "one check per reel")
        self._done(self._next(self._done(qc)))
        self.assertEqual(self._quants().location_id, self.env.ref('stock.warehouse0').lot_stock_id)

        # a second shipment at another price: first in, first out
        gate = self._to(self._order(price=90).picking_ids, self.gate)
        self._lots(gate).action_assign_and_validate()
        self.assertAlmostEqual(self.reel.total_value, 3200000)
        stock = self.env.ref('stock.warehouse0').lot_stock_id
        move = self.env['stock.move'].create({
            'product_id': self.reel.id, 'product_uom_qty': 2500, 'uom_id': self.reel.uom_id.id,
            'location_id': stock.id, 'location_dest_id': self.env.ref('stock.stock_location_customers').id})
        move._action_confirm()
        move._action_assign()
        move.picked = True
        move._action_done()
        self.assertAlmostEqual(move.value, -2500 * 70, msg="at the oldest shipment's price")
        self.assertAlmostEqual(self.reel.total_value, 3200000 - 2500 * 70)

    def test_trucks_short(self):
        """The trucks brought less: the reels counted on them, the rest at a later gate entry"""
        order = self._order()
        release = self._to(order.picking_ids, self.release)
        for name in ('T1', 'T2'):
            self.env['sg.import.truck'].create({'name': name, 'picking_id': release.id, 'line_ids': [
                Command.create({'product_id': self.reel.id, 'qty': 10000, 'reels': 4})]})
        gate = self._next(self._done(release))
        with self.assertRaisesRegex(UserError, 'Check every truck'):
            gate.button_validate()
        truck1, truck2 = gate.sg_gate_truck_ids.sorted('name')
        truck1.action_check()
        truck2.line_ids.write({'actual_qty': 7500, 'actual_reels': 3})
        truck2.action_check()
        wizard = self._lots(gate)
        self.assertEqual((wizard.line_ids.quantity, wizard.line_ids.lot_count), (17500, 7))
        action = wizard.action_assign_and_validate()
        self.assertEqual(action['res_model'], 'stock.backorder.confirmation')
        self.env['stock.backorder.confirmation'].with_context(action['context']).create({
            'pick_ids': [Command.link(gate.id)]}).process()
        self.assertEqual((gate.state, gate.move_ids.quantity, len(gate.move_line_ids.lot_id)), ('done', 17500, 7))
        self.assertEqual(self._delivery(order)['progress'], 88)
        backorder = self.env['stock.picking'].search([('backorder_id', '=', gate.id)])
        self.assertEqual(backorder.move_line_ids.quantity, 2500)
        self._lots(backorder).action_assign_and_validate()
        self.assertEqual(backorder.state, 'done')
        self.assertEqual(sum(self._quants().mapped('quantity')), 20000)
        self.assertEqual(self._quants().location_id, gate.location_dest_id)

    def test_lots_given_at_the_shipment(self):
        """A shipment on its way from before this change, with its lots: kept, not asked again"""
        ship_type = self.env.ref('standard_group_demo.pkg_picking_type_import_ship')
        ship_type.use_create_lots = True
        order = self._order()
        self._lots(order.picking_ids).action_assign_and_validate()
        lot = order.picking_ids.move_line_ids.lot_id
        self.assertTrue(lot)
        ship_type.use_create_lots = False
        gate = self._to(self._next(order.picking_ids), self.gate)
        self.assertEqual(gate.move_line_ids.lot_id, lot)
        gate.sg_gate_truck_ids.action_check()
        gate.button_validate()
        self.assertEqual(gate.state, 'done')
        self.assertEqual((self._quants().lot_id, self._quants().quantity), (lot, 20000))


@tagged('post_install', '-at_install')
class TestShipmentPortal(ShipmentCommon, HttpCase):

    def test_supplier_marks_as_shipped(self):
        Users = self.env['res.users'].with_context(no_reset_password=True)
        mills = self.env['res.partner'].create([
            {'name': 'Ship Mill', 'is_company': True, 'email': 'ship@example.com', 'country_id': self.env.ref('base.cn').id},
            {'name': 'Other Mill', 'is_company': True, 'email': 'other@example.com', 'country_id': self.env.ref('base.cn').id}])
        for mill, login in zip(mills, ('ship_mill', 'other_mill')):
            Users.create({'name': mill.name, 'login': login, 'password': login, 'partner_id': mill.id,
                          'group_ids': [Command.set(self.env.ref('base.group_portal').ids)]})
        type(self).vendor = mills[0]
        order = self._order(lc_type='sight')
        page = '/my/purchase/%s' % order.id
        yesterday = date.today() - timedelta(days=1)

        def ship(**data):
            return self.url_open(page + '/shipped', data=dict(data, csrf_token=self.csrf_token()))
        self.authenticate('ship_mill', 'ship_mill')
        html = self.url_open(page).text
        self.assertIn('Ship once our LC is opened', html)
        self.assertNotIn('/shipped"', html)
        ship(shipped_date=str(yesterday))
        self.assertNotEqual(order.picking_ids.state, 'done')

        lc = lc_accepted(order)
        lc.write({'state': 'opened', 'actual_shipment_date': False, 'latest_shipment_date': yesterday - timedelta(days=2)})
        self.assertIn('Mark as Shipped', self.url_open(page).text)
        self.authenticate('other_mill', 'other_mill')
        ship(shipped_date=str(yesterday))
        self.assertNotEqual(order.picking_ids.state, 'done', "another supplier")
        self.authenticate('ship_mill', 'ship_mill')
        self.assertIn('not later than today', ship(shipped_date=str(date.today() + timedelta(days=3))).text)
        self.assertNotEqual(order.picking_ids.state, 'done')
        html = ship(shipped_date=str(yesterday), note='B/L 4711').text
        self.assertIn('marked as shipped', html)
        self.assertNotIn('Mark as Shipped', html)
        self.assertEqual(order.picking_ids.filtered(lambda p: p.picking_type_code == 'incoming').state, 'done')
        self.assertEqual(lc.actual_shipment_date, yesterday)
        message = order.message_ids.filtered(lambda m: 'marked the order as shipped' in (m.body or ''))
        self.assertEqual(len(message), 1)
        self.assertIn('B/L 4711', message.body)
        self.assertIn('Later than the LC', message.body)
        self.assertEqual(message.author_id, mills[0])
