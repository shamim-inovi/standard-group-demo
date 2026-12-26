from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, new_test_user, tagged

from .common import customs_documents, lc_accepted
from .test_import_trucks import ImportTrucksCommon

MESSAGE = 'Enter the truck number before validating Customs Release & Dispatch'


@tagged('post_install', '-at_install')
class TestReleaseTruck(ImportTrucksCommon):
    """The Customs Release & Dispatch waits for a truck number: Validate opens a dialog that asks
    for it; the Gate Entry shows it, read-only"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.clerk = new_test_user(cls.env, 'release_clerk', groups='stock.group_stock_user')

    def _wizard(self, release):
        action = release.button_validate()
        self.assertEqual(action['res_model'], 'sg.release.truck.wizard')
        self.assertNotEqual(release.state, 'done')
        return self.env['sg.release.truck.wizard'].with_user(release.env.user).browse(action['res_id'])

    def test_blocked_without_truck(self):
        release = self._to_release().with_user(self.clerk)
        self.assertFalse(release.sg_truck_ids)
        with self.assertRaisesRegex(UserError, MESSAGE):
            release._action_done()
        release.move_ids.picked = True
        with self.assertRaisesRegex(UserError, MESSAGE):
            release._action_done()
        wizard = self._wizard(release)
        for number in (False, '   '):
            wizard.write({'truck_number': number, 'driver_name': 'Karim'})
            with self.assertRaisesRegex(UserError, 'Enter the truck number'):
                wizard.action_validate()
            with self.assertRaisesRegex(UserError, 'Enter the truck number'):
                wizard.action_save()
        self.assertFalse(release.sg_truck_ids)
        self.assertNotEqual(release.state, 'done')
        with self.assertRaises(AssertionError), Form(wizard) as form:  # required in the dialog
            form.truck_number = False

    def test_dialog_validates(self):
        """The number alone is enough, the goods are filled; the truck goes to the Gate Entry"""
        release = self._to_release().with_user(self.clerk)
        wizard = self._wizard(release)
        with Form(wizard) as form:
            form.truck_number = ' CTG-TA-11-0042 '
        wizard.action_validate()
        self.assertEqual(release.state, 'done')
        truck = release.sg_truck_ids
        self.assertEqual((truck.name, truck.driver_name, truck.driver_mobile), ('CTG-TA-11-0042', False, False))
        self.assertFalse(truck.challan_no or truck.transport_partner_id or truck.transport_charge)
        self.assertEqual((truck.line_ids.product_id, truck.line_ids.qty), (self.liner, 20000))
        gate = self._next(release)
        self.assertEqual(gate.sg_gate_truck_ids, truck)
        self.assertEqual(gate.sg_gate_truck_ids.display_name, 'CTG-TA-11-0042')
        # on the Gate Entry's form, read-only
        arch = gate.get_view(self.env.ref('stock.view_picking_form').id)['arch']
        self.assertRegex(arch, r'<field name="sg_gate_truck_ids"[^>]*readonly="(1|True)"')
        # the gate receives as before, once the truck is checked
        with self.assertRaisesRegex(UserError, 'Check every truck'):
            gate.button_validate()
        truck.action_check()
        self.assertEqual(truck.state, 'checked_ok')
        gate.button_validate()
        self.assertEqual((gate.state, gate.move_ids.quantity), ('done', 20000))

    def test_save_without_validating(self):
        release = self._to_release().with_user(self.clerk)
        wizard = self._wizard(release)
        wizard.write({'truck_number': 'CTG-TA-11-0043', 'driver_name': 'Karim', 'driver_phone': '01711000000'})
        wizard.action_save()
        self.assertNotEqual(release.state, 'done', "saved only")
        truck = release.sg_truck_ids
        self.assertEqual((truck.name, truck.driver_name, truck.driver_mobile), ('CTG-TA-11-0043', 'Karim', '01711000000'))
        release.button_validate()
        self.assertEqual(release.state, 'done', "asked once")
        self.assertEqual(release.sg_truck_ids, truck)

    def test_full_truck_form(self):
        """Every detail of the truck, its goods filled from the transfer, no lot number"""
        release = self._to_release().with_user(self.clerk)
        wizard = self._wizard(release)
        self.assertEqual((wizard.line_ids.product_id, wizard.line_ids.qty, wizard.line_ids.uom_id, wizard.line_ids.reels),
                         (self.liner, 20000, self.liner.uom_id, 0))
        meghna = self.env.ref('standard_group_demo.pkg_vendor_meghna_transport')
        with Form(wizard) as form:
            form.truck_number = 'CTG-TA-11-0045'
            form.driver_name = 'Karim'
            form.driver_phone = '01711000000'
            form.challan_no = 'CH-45'
            form.transport_partner_id = meghna
            self.assertGreater(form.transport_charge, 0, "the agency's price")
            form.transport_charge = 23500
            with form.line_ids.edit(0) as line:
                line.reels = 10
        wizard.action_validate()
        self.assertEqual(release.state, 'done')
        truck = release.sg_truck_ids
        self.assertRecordValues(truck, [{
            'name': 'CTG-TA-11-0045', 'driver_name': 'Karim', 'driver_mobile': '01711000000', 'challan_no': 'CH-45',
            'transport_partner_id': meghna.id, 'transport_charge': 23500, 'qty_total': 20000, 'reels_total': 10}])
        self.assertRecordValues(truck.line_ids, [{
            'product_id': self.liner.id, 'qty': 20000, 'reels': 10, 'actual_qty': 20000, 'actual_reels': 10, 'lot_id': False}])
        for view in ('view_sg_import_truck_dispatch_form', 'view_sg_import_truck_gate_form', 'view_sg_release_truck_wizard_form'):
            view = self.env.ref('standard_group_demo.%s' % view)
            arch = self.env[view.model].get_view(view.id)['arch']
            self.assertNotIn('name="lot_id"', arch)
            self.assertIn('name="reels"', arch)

    def test_goods_of_the_popup(self):
        """More than the transfer, or less than nothing: refused; a truck without goods: allowed"""
        release = self._to_release().with_user(self.clerk)
        wizard = self._wizard(release)
        wizard.truck_number = 'CTG-TA-11-0046'
        wizard.line_ids.qty = 20001
        with self.assertRaisesRegex(ValidationError, 'more than the 20,000'):
            wizard.action_save()
        wizard.line_ids.qty = -1
        with self.assertRaisesRegex(UserError, 'cannot be negative'):
            wizard.action_save()
        self.assertFalse(release.sg_truck_ids)
        wizard.line_ids.unlink()
        wizard.action_validate()
        self.assertEqual((release.state, len(release.sg_truck_ids), len(release.sg_truck_ids.line_ids)), ('done', 1, 0))

    def test_goods_in_the_product_unit(self):
        """Bought per ton, several lines of a product: the truck's goods in the product's unit"""
        ton = self.env.ref('uom.product_uom_ton')
        order = self.order.copy({'order_line': [Command.create({
            'product_id': self.liner.id, 'product_qty': qty, 'uom_id': ton.id, 'price_unit': 700}) for qty in (10, 2.5)]})
        order.with_context(bond_limit_no_wizard=True).button_confirm()
        picking = order.picking_ids
        while picking.picking_type_id != self.release:
            picking = self._next(self._done(picking))
        wizard = self._wizard(picking)
        self.assertEqual((len(wizard.line_ids), wizard.line_ids.qty, wizard.line_ids.uom_id), (1, 12500, self.liner.uom_id))
        wizard.truck_number = 'CTG-TA-11-0047'
        wizard.action_validate()
        self.assertEqual((picking.state, picking.sg_truck_ids.qty_total), ('done', 12500))

    def test_truck_on_the_manifest(self):
        """A truck entered on the Trucks tab: no dialog"""
        release = self._to_release()
        self._truck(release, 'CTG-TA-11-0001', 20000, 40)
        release.button_validate()
        self.assertEqual(release.state, 'done')

    def test_other_steps_and_several(self):
        """No truck asked on another step; several releases at once: the message"""
        picking = self.order.picking_ids
        while picking.picking_type_id != self.release:
            self.assertFalse(picking._sg_truck_missing())
            customs_documents(picking)
            picking.button_validate()
            self.assertEqual(picking.state, 'done')
            picking = self._next(picking)
        other = picking.copy()
        other.action_confirm()
        with self.assertRaisesRegex(UserError, MESSAGE):
            (picking | other).button_validate()

    def test_po_to_stock(self):
        """The whole import with the Validate button: the truck at the release, the lots at the
        gate, WH/Stock, and the bond license deducted once, there"""
        ref = self.env.ref
        warehouse = ref('stock.warehouse0')
        liner = ref('standard_group_demo.pkg_reel_liner_150_42')
        item = ref('standard_group_demo.pkg_bond_line_liner')
        self.assertIn(liner, item.product_ids)
        order = self.env['purchase.order'].create({
            'partner_id': self.order.partner_id.id, 'lc_type': 'sight', 'sg_cf_agent_id': self.cf_agent.id,
            'order_line': [Command.create({
                'product_id': liner.id, 'product_qty': 20000, 'uom_id': liner.uom_id.id, 'price_unit': 0.7})]})
        order.with_context(bond_limit_no_wizard=True).button_confirm()
        lc_accepted(order)
        remaining = item.remaining_qty

        picking, steps = order.picking_ids, []
        while picking:
            self.assertEqual(len(picking), 1)
            self.assertEqual(item.remaining_qty, remaining, "nothing deducted before the Storage")
            if picking.picking_type_id == self.release:
                wizard = self._wizard(picking)
                wizard.truck_number = 'CTG-TA-11-0044'
                wizard.line_ids.reels = 4
                wizard.action_validate()
            elif picking.picking_type_id == self.gate:
                self.assertEqual(picking.sg_gate_truck_ids.name, 'CTG-TA-11-0044')
                picking.sg_gate_truck_ids.action_check()
                action = picking.button_validate()
                self.assertEqual(action['res_model'], 'sg.receipt.lot.wizard')
                wizard = self.env['sg.receipt.lot.wizard'].browse(action['res_id'])
                self.assertEqual(wizard.line_ids.lot_count, 4, "the reels of the truck")
                wizard.action_assign_and_validate()
                lots = picking.move_line_ids.lot_id
            else:
                customs_documents(picking)
                picking.check_ids.do_pass()
                picking.button_validate()
            self.assertEqual(picking.state, 'done', picking.picking_type_id.name)
            steps.append(picking.picking_type_id)
            item.invalidate_recordset(['remaining_qty', 'used_qty'])
            picking = self._next(picking)
        self.assertEqual(len(steps), 7)
        self.assertEqual(steps[-2:], [warehouse.qc_type_id, warehouse.store_type_id])

        self.assertEqual(len(lots), 4)
        quants = self.env['stock.quant'].search([
            ('lot_id', 'in', lots.ids), ('quantity', '>', 0), ('location_id', 'child_of', warehouse.lot_stock_id.id)])
        self.assertEqual((quants.lot_id, sum(quants.mapped('quantity'))), (lots, 20000), "all in WH/Stock")
        self.assertEqual(item.remaining_qty, remaining - 20000)
        deduction = self.env['bond.license.deduction'].search([('purchase_id', '=', order.id)])
        self.assertEqual((len(deduction), deduction.license_id, deduction.qty, deduction.picking_id.picking_type_id),
                         (1, item.license_id, 20000, warehouse.store_type_id))
