import base64

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import TransactionCase, tagged


PNG = base64.b64encode(
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f'
    b'\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82').decode()


@tagged('post_install', '-at_install')
class TestCsApproval(TransactionCase):
    """A printed Comparative Statement is kept on the requisition as a version and approved by the
    CS approval steps in their order; a quotation is accepted on an approved CS"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['supplies.cs.approver'].search([]).active = False
        groups = cls.env.ref('VendorBid.group_supplies_approver')
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        cls.checker = Users.create({'name': 'Checker', 'login': 'cs_checker', 'group_ids': [Command.set(groups.ids)]})
        cls.head = Users.create({'name': 'Head', 'login': 'cs_head', 'group_ids': [Command.set(groups.ids)]})
        # the test's user is the officer (scores, recommends, prints the CS)
        cls.env.user.write({'group_ids': [Command.link(cls.env.ref('VendorBid.group_supplies_reviewer').id)]})
        cls.Step = cls.env['supplies.cs.approver']
        cls.Step.create([
            {'sequence': 10, 'name': 'Checked by', 'user_id': cls.checker.id},
            {'sequence': 20, 'name': 'Approved by', 'user_id': cls.head.id},
        ])
        category = cls.env['product.category'].create({'name': 'Kraft Paper'})
        cls.product = cls.env['product.product'].create({'name': 'Liner', 'categ_id': category.id,
                                                      'supplier_taxes_id': [Command.clear()]})
        cls.rfp = cls.env['supplies.rfp'].create({
            'product_category_id': category.id,
            'required_date': '2099-12-31',
            'product_line_ids': [Command.create({'product_id': cls.product.id, 'product_qty': 10})],
        })
        cls.rfp.write({'state': 'approved'})
        vendors = cls.env['res.partner'].create([
            {'name': f'Mill {n}', 'email': f'mill{n}@example.com', 'supplier_rank': 1} for n in range(3)])
        cls.orders = cls.env['purchase.order'].create([{
            'partner_id': vendor.id, 'rfp_id': cls.rfp.id,
            'order_line': [Command.create({'product_id': cls.product.id, 'product_qty': 10, 'price_unit': 100 + n})],
        } for n, vendor in enumerate(vendors)])

    def setUp(self):
        super().setUp()
        # the officer recommends the two cheapest: their CS can be printed from then on (the CS
        # shows the recommended quotations only)
        self.recommended = self.orders[:2]
        self.recommended.sudo().score = 8  # scored before recommending
        self.recommended.action_recommend_quotations()

    def _print(self, orders):
        action = orders.action_print_comparative_statement()
        self.assertEqual(action['type'], 'ir.actions.act_url')
        return self.rfp.cs_ids.sorted('version', reverse=True)[:1]

    def test_versions_and_approval(self):
        two = self.orders[:2]
        cs = self._print(two)
        self.assertEqual((cs.version, cs.state, cs.order_ids), (1, 'to_approve', two))
        self.assertEqual(cs.attachment_id.mimetype, 'application/pdf')
        self.assertEqual(cs.approval_ids.mapped('state'), ['pending', 'waiting'])
        self.assertEqual(cs.activity_ids.user_id, self.checker)
        self.assertEqual(self.rfp.cs_count, 1)
        self.assertFalse(cs.prepared_signature)  # the printing user has none
        # printed again, nothing changed: the same version
        self.assertEqual(self._print(two), cs)
        # a quotation changed: a new version, the earlier one superseded
        two[0].score = 80
        cs2 = self._print(two)
        self.assertEqual(cs2.version, 2)
        self.assertEqual(cs.state, 'superseded')
        self.assertEqual(set(cs.approval_ids.mapped('state')), {'cancelled'})
        # in their order: not the head first
        with self.assertRaises(UserError):
            cs2.with_user(self.head).action_approve()
        self.checker.cs_signature = PNG
        pdf_before = cs2.attachment_id.raw
        cs2.with_user(self.checker).action_approve()
        # the approver's signature kept on the step, the PDF printed again with it
        self.assertTrue(cs2.approval_ids[0].signature)
        self.assertNotEqual(cs2.attachment_id.raw, pdf_before)
        html = cs2.attachment_id.raw.content.decode()  # HTML in tests (no wkhtmltopdf)
        self.assertIn(PNG, html)
        self.assertEqual(cs2.approval_ids.mapped('state'), ['approved', 'pending'])
        self.assertEqual(cs2.activity_ids.user_id, self.head)
        self.assertTrue(cs2.approval_ids[0].date)
        cs2.with_user(self.head).action_approve()
        self.assertEqual(cs2.state, 'approved')
        self.assertIn(cs2.name, self.rfp.message_ids[0].body)
        # accepted on an approved CS only
        two[0]._check_cs_approved()
        with self.assertRaises(UserError):
            self.orders[2]._check_cs_approved()

    def test_print_menu_and_send_for_approval(self):
        """Print > Comparative Statement: the PDF only (no version, no approval); Actions > Send CS
        for Approval: a version sent to the steps. Both: recommended quotations only"""
        action = self.recommended.action_vb_print_cs()
        self.assertEqual(action['type'], 'ir.actions.report')
        self.assertFalse(self.rfp.cs_ids, "printing keeps no version")
        with self.assertRaisesRegex(UserError, self.orders[2].name):
            self.orders.action_vb_print_cs()
        self.assertFalse(self.env.ref('VendorBid.action_server_print_cs', raise_if_not_found=False),
                         "no list action: Send CS for Approval is the requisition's button")
        self.assertEqual(self.env.ref('VendorBid.action_server_print_cs_pdf').binding_type, 'report')
        cs = self._print(self.recommended)
        self.assertEqual(cs.state, 'to_approve')

    def test_cs_status_badge(self):
        """The requisition shows its latest CS's approval: awaiting (and whom), approved, rejected"""
        self.assertFalse(self.rfp.vb_cs_status)
        cs = self._print(self.recommended)
        self.rfp.invalidate_recordset()
        self.assertEqual((self.rfp.vb_cs_status, self.rfp.vb_cs_last_id, self.rfp.vb_cs_waiting_for),
                         ('to_approve', cs, self.checker))
        cs.with_user(self.checker).action_approve()
        self.rfp.invalidate_recordset()
        self.assertEqual(self.rfp.vb_cs_waiting_for, self.head)
        cs.with_user(self.head).action_approve()
        self.rfp.invalidate_recordset()
        self.assertEqual(self.rfp.vb_cs_status, 'approved')
        self.assertFalse(self.rfp.vb_cs_waiting_for)

    def test_send_again_refused(self):
        """Send CS for Approval twice: the same CS already waits (refused); once approved, refused too"""
        self.rfp.action_vb_send_cs_for_approval()
        cs = self.rfp.cs_ids
        with self.assertRaisesRegex(UserError, 'already sent for approval'):
            self.rfp.action_vb_send_cs_for_approval()
        self.assertEqual(len(self.rfp.cs_ids), 1)
        cs.with_user(self.checker).action_approve()
        cs.with_user(self.head).action_approve()
        with self.assertRaisesRegex(UserError, 'already approved'):
            self.rfp.action_vb_send_cs_for_approval()
        self.assertEqual(len(self.rfp.cs_ids), 1, "no new version")

    def test_recommended_only(self):
        with self.assertRaisesRegex(UserError, self.orders[2].name):
            self._print(self.orders)
        self.assertEqual(self.rfp._cs_quotations(), self.recommended)

    def test_prepared_signature(self):
        self.env.user.cs_signature = PNG
        cs = self._print(self.recommended)
        self.assertTrue(cs.prepared_signature)
        # the user's own field: they can write it
        self.checker.with_user(self.checker).write({'cs_signature': PNG})

    def test_reject(self):
        cs = self._print(self.recommended)
        wizard = self.env['supplies.cs.reject.wizard'].with_user(self.checker).create(
            {'cs_id': cs.id, 'reason': 'Prices of Mill 2 to check'})
        wizard.action_reject()
        self.assertEqual(cs.state, 'rejected')
        self.rfp.invalidate_recordset()
        self.assertEqual(self.rfp.vb_cs_status, 'rejected')
        self.assertEqual(cs.approval_ids.mapped('state'), ['rejected', 'cancelled'])
        self.assertEqual(cs.approval_ids[0].comment, 'Prices of Mill 2 to check')
        self.assertFalse(cs.activity_ids)
        # back to a new recommendation: no CS before it
        self.assertEqual(self.rfp.state, 'closed')
        self.assertFalse(self.orders.filtered('recommended'))
        self.assertIn('Recommend again', self.rfp.activity_ids.mapped('summary'), "who printed it recommends again")
        with self.assertRaises(UserError):
            self._print(self.orders)
        # recommended again (another quotation): a new version for approval
        self.orders[1].sudo().score = 8  # scored before recommending
        self.orders[1].action_recommend_quotations()
        self.assertEqual(self.orders.filtered('recommended'), self.orders[1])
        self.assertEqual(self._print(self.orders[1]).version, 2)

    def test_print_after_recommendation_only(self):
        rfp = self.env['supplies.rfp'].create({
            'product_category_id': self.product.categ_id.id,
            'required_date': '2099-12-31',
            'product_line_ids': [Command.create({'product_id': self.product.id, 'product_qty': 10})],
        })
        rfp.write({'state': 'approved'})
        order = self.env['purchase.order'].create({
            'partner_id': self.orders[0].partner_id.id, 'rfp_id': rfp.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_qty': 10, 'price_unit': 100})],
        })
        with self.assertRaises(UserError):
            order.action_print_comparative_statement()
        with self.assertRaises(UserError):
            rfp.action_print_comparative_statement()

    def test_already_recommended(self):
        self.assertEqual(self.rfp.state, 'recommendation')
        with self.assertRaisesRegex(UserError, 'already recommended'):
            self.orders[1].sudo().score = 8  # scored before recommending
            self.orders[1].action_recommend_quotations()

    def test_accepted_no_new_approval(self):
        cs = self._print(self.recommended)
        cs.with_user(self.checker).action_approve()
        cs.with_user(self.head).action_approve()
        self.assertEqual(cs.state, 'approved')
        self.orders[0].with_user(self.head).sudo().action_accept()
        self.assertEqual(self.rfp.state, 'accepted')
        html = cs.attachment_id.raw.content.decode()  # HTML in tests (no wkhtmltopdf)
        self.assertIn('o_vb_cs_rec">Approved<', html, "the accepted quotation marked Approved")
        # printed after the acceptance: the approved CS, no new version, no approval
        action = self.rfp.action_print_comparative_statement()
        self.assertIn(str(cs.attachment_id.id), action['url'])
        self.assertEqual(self.rfp.cs_count, 1)
        self.assertFalse(self.rfp.cs_ids.filtered(lambda c: c.state == 'to_approve'))

    def test_no_step(self):
        self.Step.search([]).active = False
        cs = self._print(self.recommended)
        self.assertEqual(cs.state, 'approved')
        self.orders[0]._check_cs_approved()  # no approval configured: no CS needed

    # ---- Send CS for Approval: the requisition's button (20.0.1.69.0) --------------------------

    def test_send_emails_approver_no_print(self):
        """The requisition's button sends the recommended quotations' CS: no PDF download, a success
        message naming the approvers; the first approver emailed with the CS attached, the next one
        when their step comes"""
        self.checker.email = 'checker@example.com'
        self.head.email = 'head@example.com'
        action = self.rfp.action_vb_send_cs_for_approval()
        self.assertEqual((action['type'], action['tag']), ('ir.actions.client', 'display_notification'))
        self.assertEqual(action['params']['type'], 'success')
        self.assertIn('Checker', action['params']['message'])
        self.assertIn('Head', action['params']['message'])
        cs = self.rfp.cs_ids
        self.assertEqual(cs.order_ids, self.recommended, "the recommended quotations, nothing to select")
        mails = self.env['mail.mail'].search([('recipient_ids', 'in', self.checker.partner_id.id),
                                              ('model', '=', 'supplies.cs'), ('res_id', '=', cs.id)])
        self.assertEqual(len(mails), 1, "the first approver emailed once (not again for the activity)")
        self.assertEqual(mails.attachment_ids, cs.attachment_id)
        self.assertFalse(self.env['mail.mail'].search([('recipient_ids', 'in', self.head.partner_id.id),
                                                       ('res_id', '=', cs.id), ('model', '=', 'supplies.cs')]))
        cs.with_user(self.checker).action_approve()
        self.assertTrue(self.env['mail.mail'].search([('recipient_ids', 'in', self.head.partner_id.id),
                                                      ('res_id', '=', cs.id), ('model', '=', 'supplies.cs')]),
                        "the next approver emailed when their step comes")

    def test_pending_refuses_a_new_version(self):
        """A CS waiting for approval: no new version, even with another recommendation"""
        self.rfp.action_vb_send_cs_for_approval()
        self.recommended[1].sudo().recommended = False
        with self.assertRaisesRegex(UserError, 'already sent for approval'):
            self.rfp.action_vb_send_cs_for_approval()
        self.assertEqual(len(self.rfp.cs_ids), 1)

    def test_requisition_print_button_prints_only(self):
        """The requisition's Comparative Statement button: the PDF only, no version for approval"""
        action = self.rfp.action_print_comparative_statement()
        self.assertEqual(action['type'], 'ir.actions.report')
        self.assertFalse(self.rfp.cs_ids)

    def test_approved_tells_the_managers(self):
        """Approved by every step: the Procurement Managers emailed to accept a quotation, with a
        Quotation Acceptance activity on the requisition (one each)"""
        self.checker.email = 'checker@example.com'
        self.head.email = 'head@example.com'
        self.rfp.action_vb_send_cs_for_approval()
        cs = self.rfp.cs_ids
        cs.with_user(self.checker).action_approve()
        cs.with_user(self.head).action_approve()
        self.assertEqual(cs.state, 'approved')
        mail = self.env['mail.mail'].search([('model', '=', 'supplies.cs'), ('res_id', '=', cs.id),
                                             ('subject', 'ilike', 'approved: accept')])
        self.assertEqual(len(mail), 1)
        self.assertIn(self.head.partner_id, mail.recipient_ids)
        self.assertIn(self.checker.partner_id, mail.recipient_ids)
        self.assertIn(self.recommended[0].name, mail.body_html)
        acceptance = self.env.ref('VendorBid.mail_activity_type_rfp_acceptance')
        activities = self.rfp.activity_ids.filtered(lambda a: a.activity_type_id == acceptance)
        self.assertIn(self.head, activities.user_id)
        self.assertEqual(len(activities), len(activities.user_id), "one activity per manager")
        self.assertTrue(all(cs.name in str(a.note) for a in activities))
