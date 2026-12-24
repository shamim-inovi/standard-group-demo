import base64
from datetime import date, timedelta

from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, TransactionCase, tagged

from .common import customs_documents, lc_accepted

PDF = b'%PDF-1.4 customs'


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
        customs_documents(picking)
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
            self.assertTrue(all((documents - documents.filtered(
                lambda d: d.name in ('Bill of Entry', 'Customs Assessment Notice'))).mapped('optional')),
                "optional until the client says (Q-15)")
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

    def _to_customs(self):
        """The Port Discharge validated whatever is missing, with a warning"""
        discharge = self._next(self._done(self.order.picking_ids))
        self.assertEqual(discharge.picking_type_id,
                         self.env.ref('standard_group_demo.pkg_picking_type_import_discharge'))
        self.assertEqual(bool(discharge.sg_customs_warning), bool(discharge._sg_customs_missing()))
        discharge.button_validate()
        self.assertEqual(discharge.state, 'done')
        self.assertFalse(discharge.sg_customs_warning)
        customs = self._next(discharge)
        self.assertEqual(customs.picking_type_id, self.env.ref('standard_group_demo.pkg_picking_type_import_customs'))
        return customs

    def _wizard(self, picking, user=None):
        action = picking.with_user(user or self.env.user).button_validate()
        self.assertEqual(action['res_model'], 'sg.customs.wizard')
        self.assertNotEqual(picking.state, 'done')
        return self.env['sg.customs.wizard'].with_user(user or self.env.user).browse(action['res_id'])

    def _files(self, wizard):
        for line in wizard.line_ids:
            line.write({'file': base64.b64encode(PDF).decode(), 'file_name': '%s.pdf' % line.name})

    def _user(self, login, *groups):
        return self.env['res.users'].create({'name': login, 'login': login, 'email': '%s@example.com' % login, 'group_ids': [
            Command.set([self.env.ref(g).id for g in ('stock.group_stock_user',) + groups])]})

    def test_customs_agent_and_documents(self):
        """No LC: the dialog takes the C&F agent and the mandatory documents, from a stock user"""
        self.order.sg_cf_agent_id = False
        customs = self._to_customs()
        user = self._user('port_clerk')
        self.assertIn('no C&F Agent', customs.with_user(user).sg_customs_warning)
        with self.assertRaisesRegex(UserError, 'no C&F Agent'):
            customs._action_done()
        wizard = self._wizard(customs, user)
        self.assertEqual(wizard.line_ids.mapped('name'), ['Bill of Entry', 'Customs Assessment Notice'])
        self.assertTrue(wizard.needs_cf_agent)
        self.assertFalse(wizard.accept_lc or wizard.blocking)
        with self.assertRaisesRegex(UserError, 'no C&F Agent'):
            wizard.action_validate()
        wizard.cf_agent_id = self.cf_agent
        with self.assertRaisesRegex(UserError, 'Bill of Entry: not uploaded'):
            wizard.action_validate()
        self._files(wizard)
        wizard.action_validate()
        self.assertEqual(customs.state, 'done')
        self.assertEqual(self.order.sg_cf_agent_id, self.cf_agent)
        files = self.env['ir.attachment'].search([('res_model', '=', 'stock.picking'), ('res_id', '=', customs.id)])
        self.assertIn('Bill of Entry.pdf', files.mapped('name'))
        self.assertFalse(customs.activity_ids.filtered(lambda a: (a.summary or '').endswith('Bill of Entry')))

    def test_customs_document_done_without_file(self):
        """Mark Done without a file does not count; the activity's own upload does"""
        customs = self._to_customs()
        activity = customs.activity_ids.filtered(lambda a: a.summary == 'Upload: Bill of Entry')
        self.assertTrue(activity)
        activity.action_feedback()
        self.assertIn('Bill of Entry', customs._sg_missing_documents().mapped('name'))
        notice = customs.activity_ids.filtered(lambda a: a.summary == 'Upload: Customs Assessment Notice')
        file = self.env['ir.attachment'].create({'name': 'n.pdf', 'raw': PDF, 'res_model': 'stock.picking', 'res_id': customs.id})
        notice.action_feedback(attachment_ids=file.ids)
        self.assertEqual(customs._sg_missing_documents().mapped('name'), ['Bill of Entry'])
        wizard = self._wizard(customs)
        self._files(wizard)
        wizard.action_save()
        self.assertNotEqual(customs.state, 'done', "saved only")
        self.assertFalse(customs._sg_customs_missing())
        customs.button_validate()
        self.assertEqual(customs.state, 'done')

    def test_customs_accepts_the_lc(self):
        """The dialog marks the LC's documents received and accepted, for a Procurement Manager"""
        self.order.write({'lc_type': 'usance', 'lc_tenor_days': 60})
        customs = self._to_customs()
        wizard = self._wizard(customs)
        self.assertIn('no import LC yet', wizard.blocking)
        lc = lc_accepted(self.order)
        lc.write({'state': 'submitted', 'docs_received_date': False})
        self.assertIn('not opened by the bank', self._wizard(customs).blocking)
        lc.state = 'opened'
        with self.assertRaisesRegex(UserError, 'not received'):
            customs._action_done()

        # a stock user: not the LC, only the documents
        wizard = self._wizard(customs, self._user('port_clerk'))
        self.assertFalse(wizard.accept_lc)
        self.assertIn('Procurement Manager', wizard.blocking)
        self._files(wizard)
        with self.assertRaises(UserError):
            wizard.action_validate()
        wizard.sudo().accept_lc = True
        with self.assertRaisesRegex(UserError, 'A Procurement Manager accepts'):
            wizard.action_validate()
        self.assertEqual(lc.state, 'opened')

        manager = self._user('customs_manager', 'VendorBid.group_supplies_approver', 'purchase.group_purchase_user')
        wizard = self._wizard(customs, manager)
        self.assertTrue(wizard.accept_lc and wizard.needs_docs_received)
        self.assertFalse(wizard.blocking)
        self._files(wizard)
        today = date.today()
        wizard.write({'docs_received_date': today, 'acceptance_date': today - timedelta(days=1)})
        with self.assertRaisesRegex(UserError, 'check the dates'):
            wizard.action_validate()
        wizard.acceptance_date = today
        wizard.action_validate()
        self.assertEqual((lc.state, lc.docs_received_date, lc.acceptance_date), ('accepted', today, today))
        self.assertEqual(lc.maturity_date, today + timedelta(days=60))
        self.assertEqual(customs.state, 'done')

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
