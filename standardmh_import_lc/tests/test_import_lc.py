import base64
from unittest.mock import patch

import psycopg2
from datetime import date, timedelta

from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import Form, tagged
from odoo.tools import mute_logger

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

PDF = b'%PDF-1.4 test'


@tagged('post_install', '-at_install')
class TestImportLcCommon(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.po_approval_enabled = False
        manager_group = cls.env.ref('VendorBid.group_supplies_approver')
        purchase_group = cls.env.ref('purchase.group_purchase_user')
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        # the test's own user (an accountant) is a Procurement Manager and purchase user too
        cls.env.user.write({'group_ids': [Command.link(manager_group.id), Command.link(purchase_group.id)]})
        # the demo data's steps (standard_group_demo) out of the way; only a manager may write them
        cls.env['procurement.approval.step'].search([]).active = False

        def user(name, groups):
            return Users.create({'name': name, 'login': name.lower().replace(' ', '_'), 'email': f'{name[:4]}@sg.example.com',
                                 'company_id': cls.company.id, 'company_ids': [Command.set(cls.company.ids)],
                                 'group_ids': [Command.set(groups.ids)]})
        cls.checker = user('PO Checker', manager_group | purchase_group)
        cls.head = user('PO Head', manager_group | purchase_group)
        cls.officer = user('Officer', cls.env.ref('VendorBid.group_supplies_reviewer') | purchase_group)
        cls.vendor_a, cls.vendor_b = cls.env['res.partner'].create([
            {'name': 'Hebei Yongxin', 'email': 'hebei@example.com', 'supplier_rank': 1, 'is_company': True},
            {'name': 'Other Mill', 'email': 'other@example.com', 'supplier_rank': 1, 'is_company': True},
        ])
        cls.portal_a, cls.portal_b = [Users.create({
            'name': f'{vendor.name} user', 'login': f'portal_{vendor.id}', 'email': vendor.email,
            'partner_id': cls.env['res.partner'].create({'name': f'{vendor.name} user', 'email': vendor.email,
                                                         'parent_id': vendor.id}).id,
            'group_ids': [Command.set(cls.env.ref('base.group_portal').ids)],
        }) for vendor in (cls.vendor_a, cls.vendor_b)]
        cls.product = cls.env['product.product'].create({
            'name': 'Kraft Liner 150', 'type': 'consu', 'purchase_method': 'purchase',
            'supplier_taxes_id': [Command.clear()], 'standard_price': 600})
        cls.bank = cls.env['res.partner.bank'].create({
            'partner_id': cls.company.partner_id.id, 'account_number': '0001-LC', 'bank_name': 'Test Bank'})

    def _order(self, vendor=None, **vals):
        return self.env['purchase.order'].create(dict({
            'partner_id': (vendor or self.vendor_a).id,
            'user_id': self.officer.id,
            'lc_type': 'usance', 'lc_tenor_days': 30,
            'order_line': [Command.create({'product_id': self.product.id, 'product_qty': 20, 'price_unit': 600})],
        }, **vals))

    def _steps(self, scope):
        self.env['procurement.approval.step'].create([
            {'scope': scope, 'sequence': 10, 'name': 'Checked by', 'user_id': self.checker.id},
            {'scope': scope, 'sequence': 20, 'name': 'Approved by', 'user_id': self.head.id},
        ])

    def _upload_pi(self, order, number='PI-1', user=None):
        partner = (user or self.portal_a).partner_id
        return self.env['purchase.supplier.pi'].with_user(user or self.portal_a)._submit(
            order, {'pi_number': number, 'pi_date': date.today(), 'amount': order.amount_total,
                    'currency_id': order.currency_id.id}, [('pi.pdf', PDF)], partner)

    def _confirmed_with_accepted_pi(self, vendor=None, user=None):
        order = self._order(vendor)
        order.button_confirm()
        self._upload_pi(order, user=user).action_accept()
        return order

    def _mails_to(self, partner):
        return self.env['mail.mail'].search([('recipient_ids', 'in', partner.id)])


@tagged('post_install', '-at_install')
class TestPoApproval(TestImportLcCommon):

    def test_01_approval_off_confirms(self):
        order = self._order()
        order.button_confirm()
        self.assertEqual(order.state, 'purchase')
        self.assertFalse(order.po_approval_state)
        self.assertFalse(order.approval_ids)

    def test_02_approval_on_in_order_and_reject(self):
        self.company.po_approval_enabled = True
        self._steps('po')
        order = self._order()
        order.action_send_for_approval()
        self.assertEqual((order.state, order.po_approval_state), ('to approve', 'to_approve'))
        self.assertEqual(order.approval_ids.mapped('state'), ['pending', 'waiting'])
        self.assertEqual(order.activity_ids.user_id, self.checker)
        self.assertTrue(self._mails_to(self.checker.partner_id))
        # neither Odoo's Approve Order nor Send by Email before the steps
        with self.assertRaises(UserError):
            order.button_approve()
        with self.assertRaises(UserError):
            order.action_rfq_send()
        # in their order: not the head first
        with self.assertRaises(UserError):
            order.with_user(self.head).action_approve()
        order.with_user(self.checker).action_approve()
        self.assertEqual(order.state, 'to approve')
        self.assertEqual(order.activity_ids.user_id, self.head)
        # the head rejects: back to RFQ, the comment kept
        wizard_action = order.with_user(self.head).action_reject()
        self.assertEqual(wizard_action['res_model'], 'procurement.comment.wizard')
        wizard = self.env['procurement.comment.wizard'].with_user(self.head).with_context(
            wizard_action['context']).create({'comment': 'Price too high'})
        wizard.action_confirm()
        self.assertEqual((order.state, order.po_approval_state), ('draft', 'rejected'))
        self.assertEqual(order.approval_ids.mapped('state'), ['approved', 'rejected'])
        self.assertEqual(order.approval_ids[1].comment, 'Price too high')
        self.assertFalse(order.activity_ids)
        # sent again: new lines, both approve, the last one confirms
        order.action_send_for_approval()
        self.assertEqual(order.approval_ids.filtered(lambda a: a.state != 'cancelled').mapped('state'),
                         ['approved', 'rejected', 'pending', 'waiting'])
        order.with_user(self.checker).action_approve()
        order.with_user(self.head).action_approve()
        self.assertEqual((order.state, order.po_approval_state), ('purchase', 'approved'))

    def test_03_approval_on_without_steps(self):
        self.company.po_approval_enabled = True
        order = self._order()
        order.button_confirm()
        self.assertEqual(order.state, 'purchase')
        self.assertIn('no PO Approval Step', ' '.join(order.message_ids.mapped('body')))

    def test_04b_approval_off_said(self):
        """PO approval off, steps configured: confirmed at once, the order says no approval was asked"""
        self.company.po_approval_enabled = False
        self._steps('po')
        order = self._order()
        order.button_confirm()
        self.assertEqual(order.state, 'purchase')
        self.assertIn('PO approval is off', ' '.join(order.message_ids.mapped('body')))

    def test_04_requisition_accept_waits_for_approval(self):
        """Accepting the quotation from the requisition does not confirm the PO: it goes for approval"""
        self.company.po_approval_enabled = True
        self._steps('po')
        self.env['supplies.cs.approver'].search([]).active = False
        category = self.env['product.category'].create({'name': 'Kraft'})
        self.product.categ_id = category
        rfp = self.env['supplies.rfp'].create({
            'product_category_id': category.id, 'required_date': '2099-12-31',
            'product_line_ids': [Command.create({'product_id': self.product.id, 'product_qty': 20})],
        })
        order = self._order(rfp_id=rfp.id)
        rfp.write({'state': 'recommendation'})
        order.recommended = True
        order.with_user(self.head).with_context(accept_justification='Only offer').action_accept_quotation()
        self.assertEqual(rfp.state, 'accepted')
        self.assertEqual((order.state, order.po_approval_state), ('to approve', 'to_approve'))
        order.with_user(self.checker).action_approve()
        order.with_user(self.head).action_approve()
        self.assertEqual(order.state, 'purchase')


@tagged('post_install', '-at_install')
class TestSupplierPi(TestImportLcCommon):

    def test_05_versions_amendment_accept(self):
        order = self._order()
        with self.assertRaises(UserError):  # not confirmed yet
            self._upload_pi(order)
        order.button_confirm()
        v1 = self._upload_pi(order, 'PI-001')
        self.assertEqual((v1.version, v1.state, v1.partner_id), (1, 'submitted', self.vendor_a))
        self.assertEqual(len(v1.attachment_ids), 1)
        self.assertTrue(self._mails_to(self.officer.partner_id))  # the buyer told
        self.assertEqual(order.supplier_pi_count, 1)
        # amendment: the comment is mandatory, the supplier emailed
        with self.assertRaises(UserError):
            self.env['procurement.comment.wizard'].create({
                'res_model': v1._name, 'res_id': v1.id, 'method': '_request_amendment', 'comment': '  '}).action_confirm()
        v1._request_amendment('Wrong HS code')
        self.assertEqual((v1.state, v1.buyer_comment), ('amendment_requested', 'Wrong HS code'))
        self.assertTrue(self._mails_to(self.vendor_a))
        v2 = self._upload_pi(order, 'PI-001-A')
        self.assertEqual((v2.version, v1.state, v2.state), (2, 'superseded', 'submitted'))
        self.assertEqual(order.supplier_pi_id, v2)
        with self.assertRaises(UserError):
            v1.action_accept()
        v2.action_accept()
        self.assertEqual(v2.state, 'accepted')
        self.assertTrue(order.pi_accepted)
        self.assertTrue(order.can_create_import_lc)
        with self.assertRaises(UserError):  # accepted: no new version
            self._upload_pi(order, 'PI-3')


@tagged('post_install', '-at_install')
class TestImportLc(TestImportLcCommon):

    def test_06_one_lc_per_order_and_needs_accepted_pi(self):
        order = self._order()
        order.button_confirm()
        with self.assertRaises(UserError):  # no PI
            self.env['purchase.import.lc'].create({'order_id': order.id})
        self._upload_pi(order)
        with self.assertRaises(UserError):  # PI not accepted yet
            self.env['purchase.import.lc'].create({'order_id': order.id})
        order.supplier_pi_id.action_accept()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        self.assertTrue(lc.name.startswith('ILC/%s/' % date.today().year))
        self.assertEqual((lc.lc_type, lc.tenor_days, lc.amount, lc.currency_id),
                         ('usance', 30, order.amount_total, order.currency_id))
        self.assertEqual(lc.supplier_pi_id, order.supplier_pi_id)
        self.assertFalse(order.can_create_import_lc)
        with self.assertRaises(UserError):
            self.env['purchase.import.lc'].create({'order_id': order.id})
        # the database refuses a second one too (unique index), past the check
        with self.assertRaises(psycopg2.IntegrityError), mute_logger('odoo.sql_db'), self.cr.savepoint():
            self.cr.execute("""INSERT INTO purchase_import_lc (name, order_id, state, lc_type, amount, currency_id)
                               VALUES ('X', %s, 'draft', 'sight', 1, %s)""", [order.id, order.currency_id.id])
        # a cancelled LC does not count
        lc._cancel('Bank refused')
        self.assertEqual(lc.state, 'cancelled')
        lc2 = self.env['purchase.import.lc'].create({'order_id': order.id})
        self.assertEqual(lc2.state, 'draft')

    def _run_to_accepted(self):
        self._steps('lc')
        order = self._confirmed_with_accepted_pi()
        bill_action = order.action_create_invoice()
        bill = self.env['account.move'].browse(bill_action['res_id'])
        bill.invoice_date = date.today()
        lc = self.env['purchase.import.lc'].browse(order.action_create_import_lc()['res_id'])
        self.assertEqual(lc.state, 'draft')
        lc.action_send_for_approval()
        self.assertEqual(lc.state, 'to_approve')
        self.assertEqual(lc.activity_ids.user_id, self.checker)
        lc.with_user(self.checker).action_approve()
        lc.with_user(self.head).action_approve()
        self.assertEqual(lc.state, 'approved')
        with self.assertRaises(UserError):
            lc._do_submit(False, date.today())
        lc._do_submit(self.bank, date.today())
        self.assertEqual((lc.state, lc.bank_id), ('submitted', self.bank))
        self.env['mail.mail'].search([]).unlink()
        # through the wizard, as from the web client: its Binary reads as a BinaryValue
        self.env['purchase.import.lc.step.wizard'].create({
            'lc_id': lc.id, 'step': 'open', 'lc_number': 'LC-0001', 'date': date.today(),
            'expiry_date': date.today() + timedelta(days=90),
            'lc_copy': base64.b64encode(PDF).decode(), 'lc_copy_name': 'lc copy.pdf',
        }).action_confirm()
        self.assertEqual(lc.state, 'opened')
        self.assertEqual(len(lc.lc_copy_ids), 1)
        self.assertEqual(bytes(lc.lc_copy_ids.file), PDF)
        mail = self._mails_to(self.vendor_a)
        self.assertTrue(mail, "the supplier is emailed when the LC is opened")
        self.assertIn('LC-0001', mail.subject)
        self.assertEqual(mail.attachment_ids.mapped('name'), ['lc copy.pdf'], "with the LC copy, by its name")
        # the supplier uploads a shipping document from the portal
        doc_type = self.env.ref('standardmh_import_lc.lc_document_type_commercial_invoice')
        lc.with_user(self.portal_a)._portal_upload_document(doc_type, 'ci.pdf', PDF, '', self.portal_a.partner_id)
        self.assertEqual(lc.document_ids.filtered('by_supplier').type_id, doc_type)
        lc._do_docs_received(date.today(), 'Late shipment')
        self.assertEqual(lc.state, 'docs_received')
        accepted_on = date.today()
        lc._do_accept(accepted_on)
        self.assertEqual(lc.state, 'accepted')
        self.assertEqual(lc.maturity_date, accepted_on + timedelta(days=30))
        self.assertEqual(bill.invoice_date_due, lc.maturity_date, "the draft bill falls due at the maturity")
        self.assertTrue(lc.activity_ids.filtered(
            lambda a: a.activity_type_id == self.env.ref('standardmh_import_lc.mail_activity_type_lc_maturity')))
        return order, lc, bill

    def test_07_flow_to_accepted(self):
        order, lc, bill = self._run_to_accepted()
        # a bill made after the acceptance falls due at the maturity too
        order.order_line.product_qty = 25
        new_bill = self.env['account.move'].browse(order.action_create_invoice()['res_id'])
        self.assertEqual(new_bill.invoice_date_due, lc.maturity_date)
        # the Vendor Bills button: the bills of the order
        self.assertEqual(lc.bill_count, 2)
        action = lc.action_view_bills()
        self.assertEqual(action['domain'], [('id', 'in', (bill | new_bill).ids)])

    def test_07b_vendor_bills_button_without_bill(self):
        """No bill yet: a message, not Odoo's crash (action_view_invoice without a bill)"""
        self._steps('lc')
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        self.assertEqual(lc.bill_count, 0)
        with self.assertRaises(UserError):
            lc.action_view_bills()
        bill = self.env['account.move'].browse(order.action_create_invoice()['res_id'])
        self.assertEqual(lc.action_view_bills()['res_id'], bill.id)

    def test_08_posted_bill_due_date_and_paid(self):
        self._steps('lc')
        order = self._confirmed_with_accepted_pi()
        bill = self.env['account.move'].browse(order.action_create_invoice()['res_id'])
        bill.invoice_date = date.today()
        bill.action_post()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        lc.write({'state': 'docs_received'})
        lc._do_accept(date.today())
        self.assertEqual(bill.invoice_date_due, lc.maturity_date, "a posted bill falls due at the maturity")
        self.assertEqual(bill.line_ids.filtered(lambda l: l.display_type == 'payment_term').date_maturity,
                         lc.maturity_date)
        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=bill.ids).create({})._create_payments()
        self.assertIn(bill.payment_state, ('paid', 'in_payment'))
        self.assertEqual(lc.state, 'paid')
        self.assertTrue(lc.payment_date)

    def test_09_no_lc_steps_manager_approves(self):
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        lc.action_send_for_approval()
        self.assertEqual(lc.state, 'to_approve')
        with self.assertRaises(UserError):
            lc.with_user(self.officer).action_approve()
        lc.with_user(self.head).action_approve()
        self.assertEqual(lc.state, 'approved')

    def test_10_lc_reject_returns_to_draft(self):
        self._steps('lc')
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        lc.action_send_for_approval()
        lc.with_user(self.checker)._reject('Wrong bank')
        self.assertEqual(lc.state, 'draft')

    def test_11_portal_isolation(self):
        order_a = self._confirmed_with_accepted_pi()
        order_b = self._confirmed_with_accepted_pi(self.vendor_b, self.portal_b)
        lc_a = self.env['purchase.import.lc'].create({'order_id': order_a.id})
        lc_b = self.env['purchase.import.lc'].create({'order_id': order_b.id})
        (lc_a | lc_b).write({'state': 'opened'})
        PiA = self.env['purchase.supplier.pi'].with_user(self.portal_a)
        LcA = self.env['purchase.import.lc'].with_user(self.portal_a)
        self.assertEqual(PiA.search([]), order_a.supplier_pi_ids)
        self.assertEqual(LcA.search([]), lc_a)
        with self.assertRaises(AccessError):
            order_b.supplier_pi_ids.with_user(self.portal_a).read(['pi_number'])
        with self.assertRaises(AccessError):
            lc_b.with_user(self.portal_a).read(['lc_number'])
        # no direct creation from the portal (only through the controllers, in sudo)
        with self.assertRaises(AccessError):
            PiA.create({'order_id': order_a.id, 'pi_number': 'X', 'pi_date': date.today(), 'amount': 1,
                        'currency_id': order_a.currency_id.id})
        # a draft LC is not shown to the supplier
        lc_a.write({'state': 'draft'})
        self.assertFalse(LcA.search([]))

    # ---- status badge, margin and the LC's payments (20.0.1.1.0) --------------------------------

    def _open(self, lc):
        lc._do_submit(self.bank, date.today())
        self.env['purchase.import.lc.step.wizard'].create({
            'lc_id': lc.id, 'step': 'open', 'lc_number': 'LC-0002', 'date': date.today(),
        }).action_confirm()

    def test_12_badge_waits_for_whom(self):
        self._steps('lc')
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        self.assertEqual(lc.status_badge_tone, 'muted')
        lc.action_send_for_approval()
        self.assertIn('PO Checker', lc.status_badge)
        self.assertIn('1 of 2', lc.status_badge)
        self.assertEqual(lc.status_badge_tone, 'warning')
        lc.with_user(self.checker).action_approve()
        lc.invalidate_recordset(['status_badge'])
        self.assertIn('PO Head', lc.status_badge)
        self.assertIn('2 of 2', lc.status_badge)

    def test_13_sight_margin_then_paid_at_acceptance(self):
        """The margin paid to the bank at the opening, the rest at the acceptance (sight): both
        linked to the LC and the PO, 100 % paid, the LC paid"""
        order = self._confirmed_with_accepted_pi()
        order.write({'lc_type': 'sight', 'lc_tenor_days': 0})
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        self.assertEqual((lc.lc_type, lc.margin_percent), ('sight', 10.0))
        self.assertAlmostEqual(lc.margin_amount, order.amount_total * 0.1)
        lc.write({'state': 'approved'})
        self._open(lc)
        margin = lc.payment_ids
        self.assertEqual(len(margin), 1)
        self.assertEqual((margin.lc_payment_kind, margin.state, margin.purchase_order_id), ('margin', 'paid', order))
        self.assertEqual(margin.partner_id, self.vendor_a, "on the supplier, like the balance")
        self.assertAlmostEqual(margin.amount, lc.margin_amount)
        self.assertAlmostEqual(lc.paid_percent, 10.0)
        self.assertEqual(order.lc_payment_ids, margin, "linked to the PO as soon as it is made")
        self.assertAlmostEqual(order.lc_paid_percent, 10.0)
        lc._do_docs_received(date.today())
        lc._do_accept(date.today())
        self.assertEqual(lc.state, 'paid')
        balance = lc.payment_ids - margin
        self.assertEqual((balance.lc_payment_kind, balance.partner_id), ('balance', self.vendor_a))
        self.assertAlmostEqual(balance.amount, order.amount_total - lc.margin_amount)
        lc.invalidate_recordset(['paid_percent', 'remaining_amount'])
        self.assertAlmostEqual(lc.paid_percent, 100.0)
        self.assertAlmostEqual(lc.remaining_amount, 0.0)
        order.invalidate_recordset(['lc_paid_percent', 'lc_payment_count'])
        self.assertEqual(order.lc_payment_count, 2)
        self.assertAlmostEqual(order.lc_paid_percent, 100.0)
        self.assertEqual(order.action_view_lc_payments()['domain'], [('id', 'in', lc.payment_ids.ids)])
        self.assertEqual(lc.status_badge, 'Paid')
        self._check_paid_against_bill(order, lc)

    def test_14_usance_bill_at_acceptance_paid_at_maturity(self):
        """Usance: the bill made at the acceptance, due after the tenor; Mark Paid records the rest"""
        product = self.env['product.product'].create({
            'name': 'Starch', 'type': 'consu', 'purchase_method': 'receive', 'supplier_taxes_id': [Command.clear()]})
        order = self._order(order_line=[Command.create({'product_id': product.id, 'product_qty': 10, 'price_unit': 100})])
        order.button_confirm()
        self._upload_pi(order).action_accept()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        self.assertEqual(product.purchase_method, 'purchase', "imported items: billed on the ordered quantities")
        lc.write({'state': 'approved'})
        self._open(lc)
        lc._do_docs_received(date.today())
        self.assertFalse(lc._vendor_bills())
        lc._do_accept(date.today())
        self.assertEqual(lc.state, 'accepted')
        bill = lc._vendor_bills()
        self.assertEqual((len(bill), bill.state), (1, 'draft'))
        self.assertEqual(bill.invoice_date_due, date.today() + timedelta(days=30))
        self.assertIn('usance', lc.status_badge)
        self.env['purchase.import.lc.step.wizard'].create({
            'lc_id': lc.id, 'step': 'paid', 'date': date.today()}).action_confirm()
        self.assertEqual(lc.state, 'paid')
        self.assertEqual(sorted(lc.payment_ids.mapped('lc_payment_kind')), ['balance', 'margin'])
        self.assertEqual(lc._vendor_bills(), bill)
        self._check_paid_against_bill(order, lc)
        self.assertEqual(bill.invoice_date_due, date.today() + timedelta(days=30), "still due at the maturity")
        lc.invalidate_recordset(['paid_percent'])
        self.assertAlmostEqual(lc.paid_percent, 100.0)

    def _check_paid_against_bill(self, order, lc):
        """The PO's bill posted and paid by all of the LC's payments, the margin included"""
        self.env.flush_all()
        bill = order.invoice_ids
        self.assertEqual((len(bill), bill.state), (1, 'posted'))
        self.assertIn(bill.payment_state, ('paid', 'in_payment'))
        self.assertEqual(bill.matched_payment_ids, lc.payment_ids)
        for payment in lc.payment_ids:
            self.assertEqual(payment.reconciled_bill_ids, bill, "the payment shows its bill")
        self.assertFalse(lc.payments_unmatched)

    def _outstanding_account(self):
        """Payments with a journal entry (an outstanding account on the bank journal), as in the demo"""
        account = self.env['account.account'].create({
            'name': 'Outstanding Payments LC', 'code': 'OUTLC1', 'account_type': 'asset_current', 'reconcile': True})
        journals = self.env['account.journal'].search([('type', '=', 'bank'), ('company_id', '=', self.company.id)])
        journals.outbound_payment_method_line_ids.payment_account_id = account

    def test_23_payments_with_entries_reconciled_with_bill(self):
        self._outstanding_account()
        order = self._confirmed_with_accepted_pi()
        order.write({'lc_type': 'sight', 'lc_tenor_days': 0})
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        lc.write({'state': 'approved'})
        self._open(lc)
        self.assertTrue(lc.payment_ids.move_id)
        lc._do_docs_received(date.today())
        lc._do_accept(date.today())
        self.assertEqual(lc.state, 'paid')
        self._check_paid_against_bill(order, lc)
        self.assertAlmostEqual(order.invoice_ids.amount_residual, 0.0)
        self.assertEqual(order.invoice_ids._get_reconciled_payments(), lc.payment_ids)

    def test_24_no_payment_without_bill(self):
        """No bill can be made (nothing to bill): the payment is refused"""
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id, 'margin_percent': 0})
        lc.write({'state': 'accepted', 'acceptance_date': date.today()})
        with patch.object(type(order), 'action_create_invoice', side_effect=UserError('Nothing to bill')), \
                self.assertRaisesRegex(UserError, 'without a vendor bill.*Nothing to bill'):
            lc._do_paid(date.today(), record_payment=True)
        self.assertFalse(lc.payment_ids)

    def test_25_match_an_lc_paid_without_bill(self):
        """An LC paid before 20.0.1.6.0: its payments on no bill, then matched by the button"""
        self._outstanding_account()
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        lc._create_lc_payment(lc.margin_amount, 'margin', date.today(), 'margin')
        lc._create_lc_payment(lc.amount - lc.margin_amount, 'balance', date.today(), 'balance')
        lc.write({'state': 'paid', 'payment_date': date.today()})
        self.assertTrue(lc.payments_unmatched)
        lc.action_match_vendor_bill()
        lc.invalidate_recordset(['payments_unmatched'])
        self._check_paid_against_bill(order, lc)

    def test_16_form_maturity_and_bank_fields(self):
        """The form: the maturity date only for a usance LC; the LC number and issue date only from
        the Opened step on (the Opened wizard sets them)"""
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        # draft: the order and the terms only; the bank and payment sections from Submitted to Bank
        form = Form(lc)
        for field in ('bank_submission_date', 'lc_number', 'docs_received_date', 'acceptance_date', 'maturity_date'):
            self.assertTrue(form._get_modifier(field, 'invisible'), f"{field} hidden in draft")
        lc.state = 'submitted'
        form = Form(lc)
        self.assertFalse(form._get_modifier('bank_submission_date', 'invisible'))
        self.assertEqual(form.lc_type, 'usance')
        self.assertFalse(form._get_modifier('maturity_date', 'invisible'))
        lc.lc_type = 'sight'
        self.assertTrue(Form(lc)._get_modifier('maturity_date', 'invisible'), "an LC at sight shows no maturity")
        lc.lc_type = 'usance'
        self.assertFalse(Form(lc)._get_modifier('maturity_date', 'invisible'))
        for state in ('draft', 'to_approve', 'approved', 'submitted'):
            lc.state = state
            form = Form(lc)
            for field in ('lc_number', 'issue_date'):
                self.assertTrue(form._get_modifier(field, 'readonly'), f"{field} read-only when {state}")
        lc.state = 'approved'
        self._open(lc)
        self.assertEqual(lc.state, 'opened')
        form = Form(lc)
        form.lc_number = 'LC-0002-A'  # correctable once opened
        form.save()
        self.assertEqual(lc.lc_number, 'LC-0002-A')

    def test_26_old_margin_gets_its_supplier(self):
        """The margins paid without a partner (before 20.0.1.7.0), with and without a journal entry"""
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        margin = lc._create_lc_payment(lc.margin_amount, 'margin', date.today(), 'margin')
        self.env.flush_all()
        self.env.cr.execute("UPDATE account_payment SET partner_id = NULL WHERE id = %s", [margin.id])
        if margin.move_id:
            self.env.cr.execute("UPDATE account_move_line SET partner_id = NULL WHERE move_id = %s", [margin.move_id.id])
        self.env.invalidate_all()
        self.assertFalse(margin.partner_id)
        lc._set_margin_supplier()
        self.env.invalidate_all()
        self.assertEqual(margin.partner_id, self.vendor_a)
        self.assertEqual(margin.state, 'paid')
        self.assertTrue(all(line.partner_id == self.vendor_a for line in margin.move_id.line_ids))

    def test_15_no_margin(self):
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id, 'margin_percent': 0})
        lc.write({'state': 'approved'})
        self._open(lc)
        self.assertFalse(lc.payment_ids, "no margin, no margin payment")


@tagged('post_install', '-at_install')
class TestLcLinkedDocuments(TestImportLcCommon):
    """The LC's Documents show the PO's latest vendor quotation PDF, its accepted supplier PI and
    the company's papers, without an upload"""

    def _paper(self, xmlid, data, name):
        return self.env['res.company.lc.document'].create({
            'company_id': self.company.id, 'type_id': self.env.ref(f'standardmh_import_lc.{xmlid}').id,
            'file': base64.b64encode(data).decode(), 'file_name': name})

    def _linked(self, lc, source):
        return lc.document_ids.filtered(lambda d: d.source == source)

    def test_po_documents_and_company_papers(self):
        irc = self._paper('lc_document_type_company_irc', b'%PDF irc 2026', 'irc.pdf')
        order = self._order()
        order._vb_add_quotation_pdf('quote v1.pdf', b'%PDF quotation one')
        order._vb_add_quotation_pdf('quote v2.pdf', b'%PDF quotation two')
        order.button_confirm()
        v1 = self._upload_pi(order, 'PI-1')
        v1._request_amendment('Wrong HS code')
        v2 = self.env['purchase.supplier.pi'].with_user(self.portal_a)._submit(
            order, {'pi_number': 'PI-1-A', 'pi_date': date.today(), 'amount': order.amount_total,
                    'currency_id': order.currency_id.id}, [('pi-a.pdf', b'%PDF pi amended')], self.portal_a.partner_id)
        v2.action_accept()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})

        quotation = self._linked(lc, 'po_quotation')
        self.assertEqual(len(quotation), 1, "the latest quotation PDF only")
        self.assertEqual(bytes(quotation.file), b'%PDF quotation two')
        self.assertEqual(quotation.type_id, self.env.ref('standardmh_import_lc.lc_document_type_vendor_quotation'))
        pi = self._linked(lc, 'supplier_pi')
        self.assertEqual(len(pi), 1, "the accepted PI's file, not the amended one's")
        self.assertEqual(bytes(pi.file), b'%PDF pi amended')
        paper = self._linked(lc, 'company')
        self.assertEqual((paper.company_document_id, bytes(paper.file)), (irc, b'%PDF irc 2026'))

        # a new paper and a renewed IRC reach the LC not yet submitted
        erc = self._paper('lc_document_type_company_erc', b'%PDF erc', 'erc.pdf')
        irc.write({'file': base64.b64encode(b'%PDF irc 2027').decode(), 'file_name': 'irc 2027.pdf'})
        papers = self._linked(lc, 'company')
        self.assertEqual(papers.company_document_id, irc | erc)
        self.assertEqual(bytes(papers.filtered(lambda d: d.company_document_id == irc).file), b'%PDF irc 2027')
        self.assertEqual(len(self._linked(lc, 'po_quotation') | self._linked(lc, 'supplier_pi')), 2, "not doubled")

        # submitted: what went to the bank stays, a missing paper is still added
        lc.action_send_for_approval()
        lc.action_approve()
        lc._do_submit(self.bank, date.today())
        irc.write({'file': base64.b64encode(b'%PDF irc 2028').decode()})
        erc.unlink()
        bin_paper = self._paper('lc_document_type_company_bin', b'%PDF bin', 'bin.pdf')
        papers = self._linked(lc, 'company')
        self.assertEqual(bytes(papers.filtered(lambda d: d.company_document_id == irc).file), b'%PDF irc 2027')
        self.assertEqual(len(papers), 3, "the ERC sent stays, the BIN is added")
        self.assertIn(bin_paper, papers.company_document_id)

        # the supplier's portal never shows the company's papers
        lc.write({'state': 'opened'})
        self.assertFalse(self.env['purchase.import.lc.document'].with_user(self.portal_a).search(
            [('lc_id', '=', lc.id), ('source', '=', 'company')]))
        self.assertTrue(self.env['purchase.import.lc.document'].with_user(self.portal_a).search(
            [('lc_id', '=', lc.id), ('source', '=', 'supplier_pi')]))

    def test_company_papers_button(self):
        action = self.company.action_view_lc_documents()
        papers = self.env['res.company.lc.document'].search(action['domain'])
        types = self.env['purchase.import.lc.document.type'].search([('company_document', '=', True)])
        self.assertEqual(papers.type_id, types, "one line per company paper to upload")
        self.assertEqual(papers.mapped('type_id.name')[:2], ['IRC (Import Registration Certificate)',
                                                             'ERC (Export Registration Certificate)'])
        self.assertEqual(self.company.lc_document_count, 0)
        papers[0].write({'file': base64.b64encode(b'%PDF irc').decode(), 'file_name': 'irc.pdf'})
        self.company.invalidate_recordset(['lc_document_count'])
        self.assertEqual(self.company.lc_document_count, 1)
        self.company.action_view_lc_documents()
        self.assertEqual(len(self.company.lc_document_ids), len(types), "no line made twice")

    def test_16_po_status_badge(self):
        """The PO's badge: waiting for the supplier's PI, the PI to review, accepted, then the LC"""
        order = self._order()
        order.button_confirm()
        self.assertEqual((order.import_status_badge, order.import_status_tone),
                         ("Waiting for the supplier's Proforma Invoice", 'muted'))
        pi = self._upload_pi(order)
        order.invalidate_recordset(['import_status_badge', 'import_status_tone'])
        self.assertIn('waiting for your review', order.import_status_badge)
        self.assertEqual(order.import_status_tone, 'warning')
        pi.action_accept()
        order.invalidate_recordset(['import_status_badge', 'import_status_tone'])
        self.assertIn('accepted', order.import_status_badge)
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        lc.write({'state': 'submitted', 'bank_id': self.bank.id})
        order.invalidate_recordset(['import_status_badge', 'import_status_tone'])
        self.assertIn(lc.name, order.import_status_badge)
        self.assertIn('Submitted to Test Bank', order.import_status_badge)

    def test_17_submit_to_bank_preview_and_email(self):
        """Submit to Bank: today's date, a preview of the email and its attachments, then the
        application (PDF, kept on the LC) and the documents emailed to the bank's LC desk"""
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        lc.write({'state': 'approved'})
        self.bank.lc_email = 'lc.desk@testbank.example.com'
        wizard = self.env['purchase.import.lc.step.wizard'].with_context(
            default_lc_id=lc.id, default_step='submit', default_bank_id=self.bank.id).create({})
        self.assertEqual(wizard.bank_email, 'lc.desk@testbank.example.com')
        self.assertIn(lc.name, wizard.preview_subject)
        self.assertIn(self.vendor_a.name, wizard.preview_body)
        self.assertTrue(wizard.submit_document_ids, "the PO's PI goes with the application")
        self.assertEqual(wizard.action_preview_application()['type'], 'ir.actions.report')
        wizard.action_confirm()
        self.assertEqual((lc.state, lc.bank_submission_date), ('submitted', date.today()))
        application = self.env.ref('standardmh_import_lc.lc_document_type_lc_application')
        self.assertTrue(lc.document_ids.filtered(lambda d: d.type_id == application), "the application kept on the LC")
        mail = self.env['mail.mail'].search([('model', '=', lc._name), ('res_id', '=', lc.id),
                                             ('email_to', '=', 'lc.desk@testbank.example.com')])
        self.assertEqual(len(mail), 1)
        self.assertGreaterEqual(len(mail.attachment_ids), 2, "the application and the PI")
        self.assertTrue(any(name.startswith('LC Application') for name in mail.attachment_ids.mapped('name')))

    def test_18_submit_without_bank_email(self):
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        lc.write({'state': 'approved'})
        lc._do_submit(self.bank)
        self.assertEqual((lc.state, lc.bank_submission_date), ('submitted', date.today()))
        self.assertFalse(self.env['mail.mail'].search([('model', '=', lc._name), ('res_id', '=', lc.id),
                                                       ('email_to', '!=', False)]))

    def test_19_actual_shipment_from_bill_of_lading(self):
        """The supplier's Bill of Lading: the goods are on board, the Actual Shipment Date set"""
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        lc.write({'state': 'opened'})
        self.assertFalse(lc.actual_shipment_date)
        invoice = self.env.ref('standardmh_import_lc.lc_document_type_commercial_invoice')
        lc.with_user(self.portal_a)._portal_upload_document(invoice, 'ci.pdf', PDF, '', self.portal_a.partner_id)
        self.assertFalse(lc.actual_shipment_date)
        bl = self.env.ref('standardmh_import_lc.lc_document_type_bill_of_lading')
        lc.with_user(self.portal_a)._portal_upload_document(bl, 'bl.pdf', PDF, '', self.portal_a.partner_id)
        self.assertEqual(lc.actual_shipment_date, date.today())
        self.assertIn('ship by', lc._fields['latest_shipment_date'].help)

    def test_20_bank_submission_date_managers_only(self):
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        lc.write({'state': 'approved'})
        lc._do_submit(self.bank)
        self.assertEqual(lc.bank_submission_date, date.today())
        with self.assertRaises(UserError):
            lc.with_user(self.officer).write({'bank_submission_date': date.today() - timedelta(days=1)})
        lc.with_user(self.head).write({'bank_submission_date': date.today() + timedelta(days=1)})
        self.assertEqual(lc.bank_submission_date, date.today() + timedelta(days=1))
        self.assertTrue(lc._fields['bank_submission_date'].tracking, "a change is logged in the chatter")

    def test_21_expiry_from_latest_shipment(self):
        """The expiry proposed 21 days after the latest shipment date (the presentation period),
        still editable"""
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        form = Form(lc)
        form.latest_shipment_date = date(2027, 3, 1)
        self.assertEqual(form.expiry_date, date(2027, 3, 22))
        form.expiry_date = date(2027, 4, 1)
        form.save()
        self.assertEqual(lc.expiry_date, date(2027, 4, 1))
        lc2 = self.env['purchase.import.lc'].create({'order_id': self._confirmed_with_accepted_pi().id,
                                                     'latest_shipment_date': date(2027, 5, 10)})
        self.assertEqual(lc2.expiry_date, date(2027, 5, 31))

    def test_22_actual_shipment_by_the_team(self):
        order = self._confirmed_with_accepted_pi()
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        lc.with_user(self.officer).write({'actual_shipment_date': date.today()})
        self.assertEqual(lc.actual_shipment_date, date.today())
        outsider = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Outsider', 'login': 'lc_outsider', 'group_ids': [Command.set(self.env.ref('base.group_user').ids)]})
        with self.assertRaises((UserError, AccessError)):
            lc.with_user(outsider).write({'actual_shipment_date': date.today() - timedelta(days=1)})


@tagged('post_install', '-at_install')
class TestLcBankOrder(TestLcLinkedDocuments):
    """Without a vendor quotation PDF, the order printed by Odoo is the LC's quotation; the bank
    gets the documents in a fixed order"""

    def test_printed_quotation_and_bank_order(self):
        bin_paper = self._paper('lc_document_type_company_bin', b'%PDF bin', 'bin.pdf')
        irc = self._paper('lc_document_type_company_irc', b'%PDF irc', 'irc.pdf')
        order = self._confirmed_with_accepted_pi()
        self.assertFalse(order.vb_quotation_pdf_ids)
        lc = self.env['purchase.import.lc'].create({'order_id': order.id})
        quotation = self._linked(lc, 'po_quotation')
        self.assertEqual(len(quotation), 1, "the order printed by Odoo stands for the quotation")
        self.assertEqual(quotation.source_attachment_id, order.lc_quotation_print_id)
        self.assertIn('printed by Odoo', quotation.file_name)
        lc._sync_linked_documents()
        self.assertEqual(len(self._linked(lc, 'po_quotation')), 1, "printed once")
        # an uploaded document and the papers: the bank's order, whatever the upload order
        other = self.env['purchase.import.lc.document'].create({
            'lc_id': lc.id, 'type_id': self.env.ref('standardmh_import_lc.lc_document_type_other').id,
            'file': base64.b64encode(b'%PDF other').decode(), 'file_name': 'other.pdf'})
        lc.write({'state': 'approved'})
        self.bank.lc_email = 'lc.desk@testbank.example.com'
        wizard = self.env['purchase.import.lc.step.wizard'].with_context(
            default_lc_id=lc.id, default_step='submit', default_bank_id=self.bank.id).create({})
        wizard.action_confirm()
        mail = self.env['mail.mail'].search([('model', '=', lc._name), ('res_id', '=', lc.id),
                                             ('email_to', '=', 'lc.desk@testbank.example.com')])
        names = mail.attachment_ids.sorted('id').mapped('name')
        self.assertTrue(names[0].startswith('LC Application'))
        self.assertEqual(names[1:], [quotation.file_name, 'pi.pdf', irc.file_name, bin_paper.file_name,
                                     other.file_name])
