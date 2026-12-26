from odoo.fields import Command
from odoo.tests import Form, new_test_user, tagged

from .common import customs_documents
from .test_shipment import ShipmentCommon


class ImportMissingCommon(ShipmentCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        cls.missing = ref('standard_group_demo.pkg_location_import_missing')
        cls.road = ref('standard_group_demo.pkg_location_import_road')
        cls.discharge = ref('standard_group_demo.pkg_picking_type_import_discharge')
        cls.clerk = new_test_user(cls.env, 'missing_clerk', groups='stock.group_stock_user')

    def _on_hand(self, location, lot=None):
        domain = [('product_id', '=', self.reel.id), ('location_id', '=', location.id)]
        if lot is not None:
            domain.append(('lot_id', '=', lot.id))
        return sum(self.env['stock.quant'].search(domain).mapped('quantity'))

    def _at_gate(self, **vals):
        """20,000 on one truck of 10 reels, at the gate"""
        release = self._to(self._order(**vals).picking_ids, self.release)
        wizard = self.env['sg.release.truck.wizard'].browse(release.button_validate()['res_id'])
        wizard.truck_number = 'MISS-1'
        wizard.line_ids.reels = 10
        wizard.action_validate()
        return self._next(release)

    def _receive(self, gate, qty, backorder=False):
        gate = gate.with_user(self.clerk)
        gate.sg_gate_truck_ids.line_ids.actual_qty = qty
        gate.sg_gate_truck_ids.action_check()
        self._close(gate, gate.button_validate(), backorder)
        return gate.sudo()

    def _close(self, picking, action, backorder=False):
        if isinstance(action, dict) and action['res_model'] == 'sg.receipt.lot.wizard':
            action = self.env[action['res_model']].with_user(picking.env.user).browse(action['res_id']).action_assign_and_validate()
        if isinstance(action, dict):
            self.assertEqual(action['res_model'], 'stock.backorder.confirmation')
            wizard = Form.from_action(picking.env, action).save()
            wizard.process() if backorder else wizard.process_cancel_backorder()
        self.assertEqual(picking.state, 'done')

    def _scraps(self, picking):
        return self.env['stock.move'].search([('picking_id', '=', picking.id), ('is_scrap', '=', True)])


@tagged('post_install', '-at_install')
class TestImportMissing(ImportMissingCommon):
    """Goods that did not come, on an import step closed without backorder: off the road, out of
    the stock value"""

    def test_gate_without_backorder(self):
        """200 short: out of the road and of the stock value, the claim as before"""
        gate = self._at_gate()
        self.assertAlmostEqual(self.reel.total_value, 1400000)
        self._receive(gate, 19800)
        self.assertEqual((self._on_hand(self.road), self._on_hand(self.missing)), (0, 200))
        self.assertEqual(self._on_hand(gate.location_dest_id), 19800)
        self.assertEqual(len(gate.move_line_ids.lot_id), 10)
        self.assertAlmostEqual(self.reel.total_value, 1386000)
        scrap = self._scraps(gate)
        self.assertRecordValues(scrap, [{'state': 'done', 'quantity': 200, 'location_id': self.road.id,
                                         'location_dest_id': self.missing.id, 'origin': gate.name}])
        self.assertFalse(scrap.account_move_id, "valued at the closing: no entry before it")
        self.assertNotIn(scrap, gate.move_ids, "apart from what the gate received")
        self.assertIn('did not arrive', ' '.join(gate.message_ids.mapped('body')))
        self.assertTrue(gate.claim_shortage_offered)
        gate.action_create_shortage_claim()
        self.assertRecordValues(gate.claim_ids.line_ids, [
            {'qty_expected': 20000, 'qty_received': 19800, 'qty_claimed': 200, 'qty_net': 100}])
        qc = self._next(gate)
        self.assertEqual(sum(qc.move_ids.mapped('product_uom_qty')), 19800)

    def test_loss_account(self):
        """The location's Loss Account: the entry at once"""
        account = self.env['account.account'].search([
            ('account_type', '=', 'expense'), ('company_ids', 'in', self.env.company.id)], limit=1)
        self.missing.valuation_account_id = account
        self.reel.categ_id.property_valuation = 'real_time'
        gate = self._at_gate()
        self._receive(gate, 19800)
        entry = self._scraps(gate).account_move_id
        self.assertEqual(entry.state, 'posted')
        self.assertEqual({line.account_id: line.balance for line in entry.line_ids},
                         {account: 14000, self.reel._get_product_accounts()['stock_valuation']: -14000})

    def test_backorder_full_and_more(self):
        """Nothing is missing: the rest on a backorder, all received, or more than expected"""
        gate = self._at_gate()
        self._receive(gate, 19800, backorder=True)
        self.assertFalse(self._scraps(gate))
        self.assertEqual(self._on_hand(self.road), 200, "it may still come")
        backorder = self.env['stock.picking'].search([('backorder_id', '=', gate.id)])
        self._close(backorder, backorder.button_validate())
        self.assertEqual((self._on_hand(self.road), self._on_hand(gate.location_dest_id)), (0, 20000))
        for qty in (20000, 20100):
            gate = self._at_gate()
            self._receive(gate, qty)
            self.assertFalse(self._scraps(gate))
        self.assertEqual(self._on_hand(self.missing), 0)

    def test_backorder_short_again(self):
        """The backorder closed short in its turn: only its own rest is missing"""
        gate = self._at_gate()
        self._receive(gate, 15000, backorder=True)
        backorder = self.env['stock.picking'].search([('backorder_id', '=', gate.id)])
        backorder.move_ids.quantity = 4000
        self._close(backorder, backorder.button_validate())
        self.assertEqual((self._on_hand(self.road), self._on_hand(self.missing)), (0, 1000))
        self.assertEqual(self._scraps(backorder).quantity, 1000)

    def test_port_discharge(self):
        """Short at the port: off the sea, and nothing missing again at the gate"""
        discharge = self._to(self._order().picking_ids, self.discharge)
        customs_documents(discharge)
        discharge.move_ids.quantity = 19800
        self._close(discharge, discharge.button_validate())
        self.assertEqual((self._on_hand(discharge.location_id), self._on_hand(self.missing)), (0, 200))
        self.assertTrue(discharge.claim_shortage_offered)
        gate = self._to(self._next(discharge), self.gate)
        gate.sg_gate_truck_ids.action_check()
        self._close(gate, gate.button_validate())
        self.assertFalse(self._scraps(gate) or gate.claim_shortage_offered)
        self.assertEqual(self._on_hand(self.missing), 200)

    def test_other_goods_on_the_road(self):
        """Another import on the road, and what an old one left there with its lot: not touched"""
        lot = self.env['stock.lot'].create({'name': 'OLD-LOT', 'product_id': self.reel.id})
        self.env['stock.quant']._update_available_quantity(self.reel, self.road, 100, lot_id=lot)
        first, second = self._at_gate(), self._at_gate()
        self._receive(first, 19800)
        self.assertEqual(self._on_hand(self.missing), 200)
        self.assertEqual((self._on_hand(self.road), self._on_hand(self.road, lot)), (20100, 100))
        self._receive(second, 20000)
        self.assertEqual((self._on_hand(self.road), self._on_hand(self.missing)), (100, 200))

    def test_goods_with_their_lot(self):
        """Goods that travel with a lot from the shipment (before 24 December): lost with it"""
        ship_type = self.env.ref('standard_group_demo.pkg_picking_type_import_ship')
        ship_type.use_create_lots = True
        ship = self._order().picking_ids
        self.env['sg.receipt.lot.wizard'].browse(ship.button_validate()['res_id']).action_assign_and_validate()
        ship_type.use_create_lots = False
        lot = ship.move_line_ids.lot_id
        gate = self._to(self._next(ship), self.gate)
        gate.sg_gate_truck_ids.action_check()
        gate.move_ids.quantity = 19800
        self._close(gate, gate.button_validate())
        self.assertEqual(self._scraps(gate).lot_ids, lot)
        self.assertEqual((self._on_hand(self.road), self._on_hand(self.missing, lot)), (0, 200))
