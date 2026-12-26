from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import Form, new_test_user, tagged

from .common import customs_documents, lc_accepted
from .test_shipment import ShipmentCommon

MESSAGE = 'Create the lot number before validating Gate Entry.'


@tagged('post_install', '-at_install')
class TestGateLots(ShipmentCommon):
    """The Gate Entry waits for the lot numbers of what it receives; no step before it does"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.keeper = new_test_user(cls.env, 'gate_keeper', groups='stock.group_stock_user')

    def _at_gate(self, **vals):
        return self._to(self._order(**vals).picking_ids, self.gate)

    def _wizard(self, gate):
        """Validate refused: the lot dialog, with the message"""
        gate.sg_gate_truck_ids.action_check()  # trucks, if any: checked first, as before
        action = gate.button_validate()
        self.assertEqual(action['res_model'], 'sg.receipt.lot.wizard')
        self.assertTrue(action['context']['sg_gate_lots'])
        self.assertNotEqual(gate.state, 'done')
        return self.env['sg.receipt.lot.wizard'].with_user(gate.env.user).browse(action['res_id'])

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

    def test_weight_of_each_reel(self):
        """The dialog: a line per reel with the equal split, the weights entered kept by the lots"""
        gate = self._at_gate().with_user(self.keeper)
        wizard = self._wizard(gate)
        self.assertRecordValues(wizard.reel_ids, [{'number': 1, 'weight': 20000}])
        with Form(wizard) as form:
            with form.line_ids.edit(0) as line:
                line.lot_count = 3
            self.assertEqual([form.reel_ids.edit(i).weight for i in range(len(form.reel_ids))], [6666.6667, 6666.6667, 6666.6666])
            self.assertFalse(form.weight_warning)
            with form.reel_ids.edit(0) as reel:
                reel.weight = 7000.5
            self.assertIn('+333.8333 kg', form.weight_warning)
            with form.reel_ids.edit(2) as reel:
                reel.weight = 6332.8333
            self.assertFalse(form.weight_warning)
        self.assertEqual(wizard.reel_ids.mapped('weight'), [7000.5, 6666.6667, 6332.8333])
        wizard.action_assign_and_validate()
        self.assertEqual((gate.state, gate.move_ids.quantity), ('done', 20000))
        lines = gate.move_line_ids.sorted(lambda l: l.lot_id.name)
        self.assertEqual(lines.mapped('quantity'), [7000.5, 6666.6667, 6332.8333], "reel 1 is the first lot")
        self.assertEqual(len(lines.lot_id), 3)
        qc = self._next(gate)
        self.assertEqual(sorted(qc.move_line_ids.mapped('quantity')), [6332.8333, 6666.6667, 7000.5])

    def test_weights_must_match(self):
        """The server refuses another total, or a reel without weight, with both buttons"""
        gate = self._at_gate().with_user(self.keeper)
        wizard = self._wizard(gate)
        wizard.line_ids.lot_count = 2
        for weights in ((10000, 9900), (10000, 10100), (20000, 0), (21000, -1000)):
            for reel, weight in zip(wizard.reel_ids, weights):
                reel.weight = weight
            for button in (wizard.action_assign_and_validate, wizard.action_assign):
                with self.assertRaisesRegex(UserError, 'must match the received quantity'):
                    button()
        self.assertFalse(gate.move_line_ids.lot_id)
        self.assertNotEqual(gate.state, 'done')
        wizard.reel_ids[0].weight, wizard.reel_ids[1].weight = 10100, 9900
        wizard.action_assign()
        self.assertEqual(sorted(gate.move_line_ids.mapped('quantity')), [9900, 10100])
        gate.button_validate()
        self.assertEqual(gate.state, 'done')

    def test_weights_split_again(self):
        """Another number of lots: the equal split again. A reel line removed: refused"""
        wizard = self._wizard(self._at_gate())
        wizard.line_ids.lot_count = 4
        wizard.reel_ids[0].weight = 1
        wizard.line_ids.lot_count = 5
        self.assertEqual(wizard.reel_ids.mapped('weight'), [4000] * 5)
        self.assertEqual(wizard.reel_ids.mapped('number'), [1, 2, 3, 4, 5])
        wizard.reel_ids[4].unlink()
        with self.assertRaisesRegex(UserError, 'must match the received quantity'):
            wizard.action_assign()

    def test_weights_of_two_products(self):
        """Each product's reels against its own quantity; no weights on another receipt"""
        order = self._order()
        other = self.reel.copy({'name': 'Other reel (gate test)'})
        order = order.copy({'order_line': [
            Command.create({'product_id': product.id, 'product_qty': qty, 'price_unit': 70})
            for product, qty in ((self.reel, 20000), (other, 900))]})
        order.with_context(bond_limit_no_wizard=True).button_confirm()
        gate = self._to(order.picking_ids, self.gate)
        wizard = self._wizard(gate)
        for line, count in zip(wizard.line_ids, (2, 3)):
            line.lot_count = count
        self.assertEqual(len(wizard.reel_ids), 5)
        reels = wizard.reel_ids.filtered(lambda r: r.product_id == other)
        self.assertEqual(reels.mapped('weight'), [300] * 3)
        reels[0].weight = 400
        with self.assertRaisesRegex(UserError, r'Other reel \(gate test\): the reels weigh 1,000'):
            wizard.action_assign_and_validate()
        reels[1].weight = 200
        wizard.action_assign_and_validate()
        self.assertEqual(gate.state, 'done')
        self.assertEqual(sorted(gate.move_line_ids.filtered(lambda l: l.product_id == other).mapped('quantity')), [200, 300, 400])

    def _truck_at_gate(self, order):
        """The order's goods on one truck with their quantities, at the gate"""
        release = self._to(order.picking_ids, self.release)
        wizard = self.env['sg.release.truck.wizard'].browse(release.button_validate()['res_id'])
        wizard.truck_number = 'CTG-TA-11-0050'
        wizard.action_validate()
        gate = self._next(release)
        return gate, gate.sg_gate_truck_ids

    def test_nothing_arrived(self):
        """The truck did not come, or brought nothing: said so, by both buttons; then corrected"""
        message = r'Nothing arrived on the truck \(CTG-TA-11-0050\)'
        gate, truck = self._truck_at_gate(self._order())
        for values in ({'not_arrived': True}, {'not_arrived': False}):
            truck.write(values)
            truck.line_ids.actual_qty = 0
            truck.action_check()
            for button in (gate.button_validate, gate.action_sg_assign_lots):
                with self.assertRaisesRegex(UserError, message), self.cr.savepoint():
                    button()
            self.assertNotEqual(gate.state, 'done')
            truck.action_reset()
        truck.line_ids.actual_qty = 20000
        self._wizard(gate).action_assign_and_validate()
        self.assertEqual((gate.state, gate.move_ids.quantity), ('done', 20000))
        with self.assertRaisesRegex(UserError, 'has its lot number already'):
            gate.action_sg_assign_lots()

    def test_one_product_did_not_arrive(self):
        """None of the product with lots, but another product: received, no lot asked"""
        rope = self.env['product.product'].create({'name': 'Rope (gate test)', 'is_storable': True})
        order = self._order().copy({'order_line': [
            Command.create({'product_id': product.id, 'product_qty': qty, 'price_unit': 70})
            for product, qty in ((self.reel, 20000), (rope, 30))]})
        order.with_context(bond_limit_no_wizard=True).button_confirm()
        gate, truck = self._truck_at_gate(order)
        truck.line_ids.filtered(lambda l: l.product_id == self.reel).actual_qty = 0
        truck.action_check()
        action = gate.button_validate()
        self.assertEqual(action['res_model'], 'stock.backorder.confirmation')
        Form.from_action(self.env, action).save().process()
        self.assertEqual(gate.state, 'done')
        self.assertEqual(gate.move_ids.filtered(lambda m: m.state == 'done').product_id, rope)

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
