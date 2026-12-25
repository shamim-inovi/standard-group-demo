from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import Form, tagged

from .common import customs_documents, lc_accepted
from .test_shipment import ShipmentCommon

MESSAGE = 'Create the lot number before validating Gate Entry.'


@tagged('post_install', '-at_install')
class TestGateLots(ShipmentCommon):
    """The Gate Entry waits for the lot numbers of what it receives; no step before it does"""

    def _at_gate(self, **vals):
        return self._to(self._order(**vals).picking_ids, self.gate)

    def _wizard(self, gate):
        """Validate refused: the lot dialog, with the message"""
        gate.sg_gate_truck_ids.action_check()  # trucks, if any: checked first, as before
        action = gate.button_validate()
        self.assertEqual(action['res_model'], 'sg.receipt.lot.wizard')
        self.assertTrue(action['context']['sg_gate_lots'])
        self.assertNotEqual(gate.state, 'done')
        return self.env['sg.receipt.lot.wizard'].browse(action['res_id'])

    def _assert_refused(self, gate):
        with self.assertRaisesRegex(UserError, MESSAGE):
            self._done(gate)
        with self.assertRaisesRegex(UserError, MESSAGE):
            gate.move_ids.picked = True
            gate.move_ids._action_done()
        self.assertNotEqual(gate.state, 'done')

    def test_blocked_without_lot(self):
        gate = self._at_gate()
        self._assert_refused(gate)
        wizard = self._wizard(gate)
        self.assertIn(MESSAGE, wizard.get_view(
            self.env.ref('standard_group_demo.view_sg_receipt_lot_wizard_form').id)['arch'])
        wizard.action_assign()
        self.assertNotEqual(gate.state, 'done', "the numbers only")
        gate.button_validate()
        self.assertEqual(gate.state, 'done')
        self.assertTrue(gate.move_line_ids.lot_id)

    def test_blocked_whatever_the_lot_options(self):
        """The operation type's lot options unticked: Odoo asks for nothing, the gate still does"""
        gate = self._at_gate()
        self.gate.write({'use_create_lots': False, 'use_existing_lots': False})
        self._assert_refused(gate)
        wizard = self._wizard(gate)
        wizard.line_ids.lot_count = 2
        wizard.action_assign_and_validate()
        self.assertEqual((gate.state, len(gate.move_line_ids.lot_id)), ('done', 2))

    def test_blocked_part_without_lot(self):
        """Lots for a part of the received quantity only"""
        gate = self._at_gate()
        gate.move_line_ids.write({'lot_name': 'MILL-1', 'quantity': 15000})
        self.env['stock.move.line'].create({**gate.move_ids._prepare_move_line_vals(), 'quantity': 5000})
        self.assertEqual((len(gate.move_line_ids), gate.move_ids.quantity), (2, 20000))
        self._assert_refused(gate)
        wizard = self._wizard(gate)
        self.assertEqual(wizard.line_ids.quantity, 5000)
        wizard.action_assign_and_validate()
        self.assertEqual((gate.state, len(gate.move_line_ids.lot_id)), ('done', 2))
        self.assertIn('MILL-1', gate.move_line_ids.lot_id.mapped('name'))

    def test_partial_receipt(self):
        """The received quantity has its lot: validated, the rest asked on the backorder"""
        gate = self._at_gate()
        gate.sg_gate_truck_ids.action_check()
        gate.move_line_ids.write({'lot_name': 'MILL-1', 'quantity': 15000})
        action = gate.button_validate()
        self.assertEqual(action['res_model'], 'stock.backorder.confirmation')
        Form.from_action(self.env, action).save().process()
        self.assertEqual((gate.state, gate.move_line_ids.lot_id.name), ('done', 'MILL-1'))
        backorder = self.env['stock.picking'].search([('backorder_id', '=', gate.id)])
        self.assertEqual(backorder.move_line_ids.quantity, 5000)
        self._assert_refused(backorder)
        self._wizard(backorder).action_assign_and_validate()
        self.assertEqual(backorder.state, 'done')

    def test_not_tracked(self):
        """A product without lots passes the gate as before"""
        rope = self.env['product.product'].create({'name': 'Rope (gate test)', 'is_storable': True})
        reel = type(self).reel
        type(self).reel = rope
        self.addCleanup(setattr, type(self), 'reel', reel)
        gate = self._at_gate()
        gate.sg_gate_truck_ids.action_check()
        self.assertFalse(gate.sg_lots_missing)
        gate.button_validate()
        self.assertEqual(gate.state, 'done')

    def test_po_to_stock(self):
        """The whole import with the Validate button, a paper reel of the bond license: no lot asked
        before the gate, the same lots into WH/Stock, the license deducted once, there"""
        ref = self.env.ref
        warehouse = ref('stock.warehouse0')
        liner = ref('standard_group_demo.pkg_reel_liner_150_42')
        item = ref('standard_group_demo.pkg_bond_line_liner')
        self.assertIn(liner, item.product_ids)
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id, 'lc_type': 'sight',
            'sg_cf_agent_id': ref('standard_group_demo.pkg_vendor_halishahar_cnf').id,
            'order_line': [Command.create({
                'product_id': liner.id, 'product_qty': 20000, 'uom_id': liner.uom_id.id, 'price_unit': 0.7})]})
        order.with_context(bond_limit_no_wizard=True).button_confirm()
        lc_accepted(order)
        remaining = item.remaining_qty

        picking, steps = order.picking_ids, []
        while picking:
            self.assertEqual(len(picking), 1)
            self.assertEqual(item.remaining_qty, remaining, "nothing deducted before the Storage")
            if picking.picking_type_id == self.gate:
                wizard = self._wizard(picking)
                wizard.line_ids.lot_count = 4
                wizard.action_assign_and_validate()
                lots = picking.move_line_ids.lot_id
            else:
                customs_documents(picking)
                picking.check_ids.do_pass()
                picking.button_validate()
            self.assertEqual(picking.state, 'done', picking.picking_type_id.name)
            steps.append(picking.picking_type_id)
            if self.gate not in steps:
                self.assertFalse(picking.move_line_ids.lot_id, "no lot before the gate")
            item.invalidate_recordset(['remaining_qty', 'used_qty'])
            picking = self._next(picking)
        self.assertEqual(steps, [ref('standard_group_demo.pkg_picking_type_import_%s' % name) for name in (
            'ship', 'discharge', 'customs', 'release', 'gate')] + [warehouse.qc_type_id, warehouse.store_type_id])

        self.assertEqual(len(lots), 4)
        quants = self.env['stock.quant'].search([
            ('lot_id', 'in', lots.ids), ('quantity', '>', 0), ('location_id', 'child_of', warehouse.lot_stock_id.id)])
        self.assertEqual((quants.lot_id, sum(quants.mapped('quantity'))), (lots, 20000), "all in WH/Stock")
        self.assertEqual(item.remaining_qty, remaining - 20000)
        deduction = self.env['bond.license.deduction'].search([('purchase_id', '=', order.id)])
        self.assertEqual((len(deduction), deduction.license_id, deduction.qty, deduction.picking_id.picking_type_id),
                         (1, item.license_id, 20000, warehouse.store_type_id))
