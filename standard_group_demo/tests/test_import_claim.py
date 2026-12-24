from odoo.fields import Command
from odoo.tests import TransactionCase, tagged

from .common import customs_documents, lc_accepted


@tagged('post_install', '-at_install')
class TestImportClaim(TransactionCase):
    """NEW-05 on the import route: the gate's truck mismatch as a shortage claim, a reel failed at
    quality control as a damage claim, and the bond license on the returns"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        cls.warehouse = ref('stock.warehouse0')
        cls.release = ref('standard_group_demo.pkg_picking_type_import_release')
        cls.rejected = ref('standard_group_demo.pkg_location_qc_rejected')
        cls.item = ref('standard_group_demo.pkg_bond_line_liner')
        kg = ref('uom.product_uom_kgm')
        Product = cls.env['product.product'].with_context(default_uom_id=kg.id)
        cls.liner = Product.create({'name': 'Liner (claim test)', 'is_storable': True, 'purchase_ok': True})
        cls.reel = Product.create({'name': 'Liner reel (claim test)', 'is_storable': True, 'purchase_ok': True,
                                   'tracking': 'lot'})
        cls.item.product_ids = [Command.link(cls.liner.id), Command.link(cls.reel.id)]
        cls.point = cls.env['quality.point'].create({
            'title': 'Reel condition (test)', 'test_type_id': ref('quality_control.test_type_passfail').id,
            'measure_on': 'move_line', 'picking_type_ids': [Command.set(cls.warehouse.qc_type_id.ids)],
            'product_ids': [Command.set(cls.reel.ids)], 'failure_location_ids': [Command.set(cls.rejected.ids)],
            'claim_type': 'damage',
        })

    def _order(self, product, qty):
        order = self.env['purchase.order'].create({
            'sg_cf_agent_id': self.env.ref('standard_group_demo.pkg_vendor_halishahar_cnf').id,
            'partner_id': self.env.ref('standard_group_demo.pkg_vendor_cn_huaxin').id, 'lc_type': 'sight',
            'order_line': [Command.create({'product_id': product.id, 'product_qty': qty, 'price_unit': 0.7})],
        })
        order._sg_set_receipt_type()
        order.with_context(bond_limit_no_wizard=True).button_confirm()
        lc_accepted(order)
        return order

    def _done(self, picking):
        customs_documents(picking)
        for move in picking.move_ids:
            if not move.move_line_ids:
                move.quantity = move.product_uom_qty
            move.picked = True
        picking._action_done()
        return picking

    def _next(self, picking):
        return picking.move_ids.move_dest_ids.picking_id.filtered(lambda p: p.state not in ('done', 'cancel'))

    def test_truck_mismatch_claim(self):
        """20,000 kg on two trucks, 19,850 kg at the gate: 150 kg short, 100 kg tolerated (0.5 %),
        50 kg claimed"""
        order = self._order(self.liner, 20000)
        self.assertEqual(order.claim_tolerance, 0.5)
        picking = order.picking_ids
        while picking.picking_type_id != self.release:
            picking = self._next(self._done(picking))
        Truck = self.env['sg.import.truck']
        for name in ('T1', 'T2'):
            Truck.create({'name': name, 'picking_id': picking.id,
                          'line_ids': [Command.create({'product_id': self.liner.id, 'qty': 10000, 'reels': 20})]})
        self._done(picking)
        gate = self._next(picking)
        truck1, truck2 = gate.sg_gate_truck_ids.sorted('name')
        truck1.action_check()
        self.assertFalse(gate.claim_shortage_offered)
        truck2.line_ids.write({'actual_qty': 9850, 'actual_reels': 19})
        truck2.action_check()
        self.assertTrue(gate.claim_shortage_offered, "before the gate is validated")
        gate.action_create_shortage_claim()
        claim = gate.claim_ids
        line = claim.line_ids
        self.assertEqual((claim.claim_type, line.qty_expected, line.qty_received), ('shortage', 20000, 19850))
        self.assertAlmostEqual(line.qty_net, 50)
        self.assertIn('T2', line.reason)
        gate.with_context(skip_backorder=True, picking_ids_not_to_backorder=gate.ids).button_validate()
        self.assertEqual(gate.state, 'done')
        self.assertFalse(gate.claim_shortage_offered, "claimed once")

    def test_rejected_reel_and_bond(self):
        """A reel failed at quality control goes to Rejected, is claimed and returned: never stored,
        never deducted, so the bond balance does not move; a reel returned after the storage gives
        its quantity back"""
        order = self._order(self.reel, 20000)
        lots = self.env['stock.lot'].create([{'name': 'KPR-TEST-%s' % i, 'product_id': self.reel.id} for i in (1, 2)])
        picking = order.picking_ids
        move = picking.move_ids
        move.move_line_ids.unlink()
        for lot in lots:
            self.env['stock.move.line'].create({
                'move_id': move.id, 'picking_id': picking.id, 'product_id': self.reel.id, 'lot_id': lot.id,
                'quantity': 10000, 'location_id': move.location_id.id, 'location_dest_id': move.location_dest_id.id})
        while picking.picking_type_id != self.warehouse.qc_type_id:
            picking = self._next(self._done(picking))
        remaining = self.item.remaining_qty
        checks = picking.check_ids.filtered(lambda c: c.point_id == self.point)
        failed = checks.filtered(lambda c: c.move_line_id.lot_id == lots[1])
        (checks - failed).do_pass()
        failed.with_context(from_failure_form=True).do_fail()
        failed._move_to_failure_location(self.rejected.id, 10000)
        self._done(picking)
        storage = self._next(picking)
        self._done(storage)
        self.item.invalidate_recordset(['remaining_qty'])
        self.assertEqual(self.item.remaining_qty, remaining - 10000, "only the stored reel is deducted")

        failed.action_create_claim()
        claim = picking.claim_ids
        self.assertEqual((claim.claim_type, claim.line_ids.lot_id), ('damage', lots[1]))
        claim.action_submit()
        claim.action_return_goods()
        self.assertEqual(claim.return_picking_id.location_id, self.rejected)
        self._done(claim.return_picking_id)
        self.item.invalidate_recordset(['remaining_qty'])
        self.assertEqual(self.item.remaining_qty, remaining - 10000, "the rejected reel was never deducted")

        stored = self.env['purchase.supplier.claim'].create({
            'purchase_id': order.id, 'claim_type': 'quality',
            'line_ids': [Command.create({'product_id': self.reel.id, 'lot_id': lots[0].id, 'qty_claimed': 10000})],
        })
        stored.action_submit()
        stored.action_return_goods()
        self.assertEqual(stored.return_picking_id.location_id, self.warehouse.lot_stock_id)
        self._done(stored.return_picking_id)
        self.item.invalidate_recordset(['remaining_qty'])
        self.assertEqual(self.item.remaining_qty, remaining, "the stored reel's quantity comes back")
