from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, TransactionCase, tagged

from .common import lc_documents_received


class ImportTrucksCommon(TransactionCase):
    """An import order on its route, up to the trucks"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        cls.ship = ref('standard_group_demo.pkg_picking_type_import_ship')
        cls.release = ref('standard_group_demo.pkg_picking_type_import_release')
        cls.gate = ref('standard_group_demo.pkg_picking_type_import_gate')
        cls.cf_agent = ref('standard_group_demo.pkg_vendor_halishahar_cnf')
        cls.buyer = cls.env['res.users'].create({
            'name': 'Import Buyer', 'login': 'import_buyer', 'email': 'buyer@example.com',
            'group_ids': [Command.set([ref('purchase.group_purchase_user').id, ref('stock.group_stock_user').id])],
        })
        kg = ref('uom.product_uom_kgm')
        # not tracked, no quality point: only the route
        cls.liner = cls.env['product.product'].with_context(default_uom_id=kg.id).create(
            {'name': 'Liner (truck test)', 'is_storable': True, 'purchase_ok': True})
        cls.order = cls.env['purchase.order'].create({
            'partner_id': ref('standard_group_demo.pkg_vendor_cn_huaxin').id,
            'user_id': cls.buyer.id,
            'sg_cf_agent_id': cls.cf_agent.id,
            'order_line': [Command.create({'product_id': cls.liner.id, 'product_qty': 20000, 'price_unit': 0.7})],
        })
        cls.order._sg_set_receipt_type()
        cls.order.with_context(bond_limit_no_wizard=True).button_confirm()

    def _done(self, picking):
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        picking._action_done()
        return picking

    def _next(self, picking):
        return picking.move_ids.move_dest_ids.picking_id.filtered(lambda p: p.state not in ('done', 'cancel'))

    def _to_release(self):
        picking = self.order.picking_ids
        while picking.picking_type_id != self.release:
            picking = self._next(self._done(picking))
        return picking

    def _truck(self, release, name, qty, reels):
        return self.env['sg.import.truck'].create({
            'name': name, 'picking_id': release.id, 'driver_name': 'Driver', 'challan_no': 'CH-%s' % name,
            'line_ids': [Command.create({'product_id': self.liner.id, 'qty': qty, 'reels': reels})],
        })

    def _two_trucks_at_gate(self):
        release = self._to_release()
        truck1 = self._truck(release, 'CTG-TA-11-0001', 10000, 20)
        truck2 = self._truck(release, 'CTG-TA-11-0002', 10000, 20)
        self._done(release)
        gate = self._next(release)
        self.assertEqual(gate.picking_type_id, self.gate)
        return release, gate, truck1, truck2


@tagged('post_install', '-at_install')
class TestImportTrucks(ImportTrucksCommon):
    """NEW-03: the C&F reports on the import steps, the truck manifest at Customs Release &
    Dispatch, its check at the Gate Entry and the mismatch report"""

    def test_cf_reports_on_the_steps(self):
        """The five C&F reports are core activities of their steps; no document blocks a step"""
        core = {
            'pkg_picking_type_import_ship': {'Vessel Report'},
            'pkg_picking_type_import_discharge': {'Berthing Report'},
            'pkg_picking_type_import_customs': {'Clearance Report'},
            'pkg_picking_type_import_release': {'Delivery Report', 'Truck Report'},
        }
        for xmlid, names in core.items():
            documents = self.env.ref('standard_group_demo.%s' % xmlid).sg_document_ids
            self.assertEqual(set(documents.filtered('core').mapped('name')), names)
            self.assertTrue(all(documents.mapped('optional')), "optional until the client says (Q-15)")
            self.assertTrue(documents[0].core, "the C&F reports first")
        ship = self.order.picking_ids
        summaries = ship.activity_ids.mapped('summary')
        self.assertIn('Upload (C&F report): Vessel Report', summaries)
        self.assertIn('Upload (optional): Bill of Lading (B/L)', summaries)
        release = self._to_release()
        self.assertTrue({'Upload (C&F report): Delivery Report', 'Upload (C&F report): Truck Report'}
                        <= set(release.activity_ids.mapped('summary')))
        self.assertEqual(self._done(release).state, 'done', "open document activities do not block")
        self.assertEqual(release.sg_cf_agent_id, self.cf_agent)

    def test_port_discharge_needs_cf_agent(self):
        """No C&F Agent on the PO: the Port Discharge is refused, whatever way it is validated"""
        self.order.sg_cf_agent_id = False
        discharge = self._next(self._done(self.order.picking_ids))
        self.assertEqual(discharge.picking_type_id,
                         self.env.ref('standard_group_demo.pkg_picking_type_import_discharge'))
        stock_user = self.env['res.users'].create({
            'name': 'Port Clerk', 'login': 'port_clerk',
            'group_ids': [Command.set([self.env.ref('stock.group_stock_user').id])]})
        with self.assertRaisesRegex(UserError, 'no C&F Agent on %s' % self.order.name):
            discharge.with_user(stock_user).button_validate()
        with self.assertRaisesRegex(UserError, 'no C&F Agent'):
            self._done(discharge)
        self.assertNotEqual(discharge.state, 'done')
        self.order.sg_cf_agent_id = self.cf_agent
        discharge.invalidate_recordset(['sg_cf_agent_id'])
        self.assertEqual(discharge.sg_cf_agent_id, self.cf_agent)
        discharge.with_user(stock_user).button_validate()
        self.assertEqual(discharge.state, 'done')

    def test_port_discharge_needs_lc_documents(self):
        """Bought against an LC: the Port Discharge waits for the LC's Documents Received"""
        self.order.lc_type = 'sight'
        discharge = self._next(self._done(self.order.picking_ids))
        with self.assertRaisesRegex(UserError, 'has no import LC'):
            discharge.button_validate()
        lc = lc_documents_received(self.order)
        lc.state = 'opened'
        with self.assertRaisesRegex(UserError, 'are not received yet'):
            discharge.button_validate()
        with self.assertRaisesRegex(UserError, 'are not received yet'):
            self._done(discharge)
        lc.state = 'docs_received'
        self._done(discharge)
        self.assertEqual(discharge.state, 'done')

    def test_manifest_not_above_the_transfer(self):
        release = self._to_release()
        self._truck(release, 'T1', 12000, 24)
        self.assertIn('8,000 kg', release.sg_truck_warning, "less: a warning, more trucks may follow")
        with self.assertRaises(ValidationError):
            self._truck(release, 'T2', 9000, 18)
        self._truck(release, 'T2', 8000, 16)
        self.assertFalse(release.sg_truck_warning)

    def test_check_ok(self):
        _release, gate, truck1, truck2 = self._two_trucks_at_gate()
        self.assertEqual(gate.sg_gate_truck_ids, truck1 | truck2)
        self.assertEqual(gate.sg_truck_status, '2 trucks, 0 arrived')
        mails = self.env['mail.mail'].search([])
        truck1.action_arrived()
        truck1.action_check()
        self.assertEqual(truck1.state, 'checked_ok')
        self.assertFalse(truck1.mismatch_report_id)
        self.assertFalse(self.env['mail.mail'].search([]) - mails, "no email when all is right")
        with self.assertRaises(UserError):
            gate.button_validate()  # truck 2 not checked

    def test_mismatch_report(self):
        _release, gate, truck1, truck2 = self._two_trucks_at_gate()
        truck1.action_check()
        truck2.action_arrived()
        truck2.line_ids.write({'actual_qty': 9500, 'actual_reels': 19})
        mails = self.env['mail.mail'].search([])
        truck2.action_check()
        self.assertEqual(truck2.state, 'mismatch')
        self.assertEqual(truck2.line_ids.difference_qty, -500)
        self.assertEqual(truck2.line_ids.difference_reels, -1)
        self.assertTrue(gate.sg_truck_mismatch)
        self.assertIn(gate, self.env['stock.picking'].search([('sg_truck_mismatch', '=', True)]))
        report = truck2.mismatch_report_id
        self.assertEqual((report.res_model, report.res_id, report.mimetype), ('stock.picking', gate.id, 'application/pdf'))
        self.assertIn(report, gate.message_ids.attachment_ids)
        mail = self.env['mail.mail'].search([]) - mails
        self.assertEqual(len(mail), 1)
        self.assertIn(self.cf_agent, mail.recipient_ids)
        self.assertIn(self.buyer.partner_id, mail.recipient_ids)
        managers = self.env.ref('VendorBid.group_supplies_approver').all_user_ids.filtered('active')
        if managers:
            self.assertTrue(managers.partner_id & mail.recipient_ids, "the procurement managers")
        self.assertIn(report, mail.attachment_ids)

    def test_validate_with_less(self):
        """The gate receives what the trucks brought: a backorder for the rest (or none), the
        mismatch kept for the claim"""
        _release, gate, truck1, truck2 = self._two_trucks_at_gate()
        truck1.action_check()
        truck2.line_ids.write({'actual_qty': 9500, 'actual_reels': 19})
        truck2.action_check()
        action = gate.button_validate()
        self.assertEqual(action.get('res_model'), 'stock.backorder.confirmation')
        self.assertEqual(gate.move_ids.quantity, 19500)
        Form.from_action(self.env, action).save().process()
        self.assertEqual(gate.state, 'done')
        backorder = self.env['stock.picking'].search([('backorder_id', '=', gate.id)])
        self.assertEqual(backorder.move_ids.product_uom_qty, 500)
        self.assertEqual(truck2.gate_picking_id, gate)
        self.assertEqual((truck2.state, truck2.line_ids.difference_qty), ('mismatch', -500))
        self.assertEqual(self._next(gate).move_ids.product_uom_qty, 19500, "QC gets what arrived")

    def test_truck_not_arrived(self):
        _release, gate, truck1, truck2 = self._two_trucks_at_gate()
        truck1.action_check()
        truck2.not_arrived = True
        truck2.action_check()
        self.assertEqual(truck2.state, 'mismatch')
        self.assertEqual(truck2.actual_qty_total, 0)
        gate.with_context(skip_backorder=True, picking_ids_not_to_backorder=gate.ids).button_validate()
        self.assertEqual(gate.state, 'done')
        self.assertEqual(gate.move_ids.quantity, 10000)
