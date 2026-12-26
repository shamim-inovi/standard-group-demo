from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command
from odoo.tests import HttpCase, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestSupplierClaim(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.claim_tolerance = 0.5
        cls.kg = cls.env.ref('uom.product_uom_kgm')
        cls.warehouse = cls.env['stock.warehouse'].create({
            'name': 'Claim WH', 'code': 'CLWH', 'reception_steps': 'one_step', 'company_id': cls.company.id})
        cls.reject = cls.env['stock.location'].create({
            'name': 'Rejected', 'usage': 'internal', 'location_id': cls.warehouse.view_location_id.id})
        Product = cls.env['product.product'].with_context(default_uom_id=cls.kg.id)
        cls.paper = Product.create({'name': 'Kraft liner', 'is_storable': True, 'purchase_ok': True})
        cls.reel = Product.create({'name': 'Kraft reel', 'is_storable': True, 'purchase_ok': True, 'tracking': 'lot'})
        cls.vendor = cls.env['res.partner'].create({'name': 'Mill A', 'email': 'mill.a@example.com'})
        cls.other_vendor = cls.env['res.partner'].create({'name': 'Mill B', 'email': 'mill.b@example.com'})
        cls.buyer = cls.env['res.users'].create({
            'name': 'Claim Buyer', 'login': 'claim_buyer', 'email': 'claim.buyer@example.com',
            'group_ids': [Command.set([cls.env.ref('purchase.group_purchase_manager').id,
                                       cls.env.ref('stock.group_stock_user').id])],
        })

    def _po(self, product, qty, price=2.0, vendor=None):
        order = self.env['purchase.order'].create({
            'partner_id': (vendor or self.vendor).id,
            'user_id': self.buyer.id,
            'picking_type_id': self.warehouse.in_type_id.id,
            'order_line': [Command.create({'product_id': product.id, 'product_qty': qty, 'price_unit': price})],
        })
        order.button_confirm()
        return order

    def _receive_short(self, order, qty):
        """Receive qty and close the receipt without backorder"""
        picking = order.picking_ids
        picking.move_ids.quantity = qty
        picking.move_ids.picked = True
        picking.with_context(cancel_backorder=True)._action_done()
        return picking

    def test_shortage_within_tolerance(self):
        order = self._po(self.paper, 1000)
        picking = self._receive_short(order, 996)
        self.assertFalse(picking.claim_shortage_offered, "4 kg short, 5 kg tolerated")

    def test_shortage_above_tolerance(self):
        order = self._po(self.paper, 20000, price=0.7)
        picking = self._receive_short(order, 19850)
        self.assertTrue(picking.claim_shortage_offered)
        picking.action_create_shortage_claim()
        claim = picking.claim_ids
        self.assertEqual((claim.claim_type, claim.tolerance, claim.purchase_id), ('shortage', 0.5, order))
        line = claim.line_ids
        self.assertEqual((line.qty_expected, line.qty_received, line.qty_claimed), (20000, 19850, 150))
        self.assertAlmostEqual(line.qty_tolerance, 100)
        self.assertAlmostEqual(line.qty_net, 50, msg="150 kg short less 100 kg tolerance")
        self.assertAlmostEqual(claim.amount_claimable, 35)
        self.assertFalse(picking.claim_shortage_offered, "claimed once")

    def test_quality_failure(self):
        point = self.env['quality.point'].create({
            'title': 'Reel condition', 'test_type_id': self.env.ref('quality_control.test_type_passfail').id,
            'measure_on': 'move_line', 'picking_type_ids': [Command.set(self.warehouse.in_type_id.ids)],
            'product_ids': [Command.set(self.reel.ids)], 'failure_location_ids': [Command.set(self.reject.ids)],
            'claim_type': 'damage',
        })
        order = self._po(self.reel, 1000)
        picking = order.picking_ids
        lot1 = self.env['stock.lot'].create({'name': 'REEL-0001', 'product_id': self.reel.id})
        lot2 = self.env['stock.lot'].create({'name': 'REEL-0002', 'product_id': self.reel.id})
        move = picking.move_ids
        move.move_line_ids.unlink()
        for lot in (lot1, lot2):
            self.env['stock.move.line'].create({
                'move_id': move.id, 'picking_id': picking.id, 'product_id': self.reel.id, 'lot_id': lot.id,
                'quantity': 500, 'location_id': move.location_id.id, 'location_dest_id': move.location_dest_id.id})
        checks = picking.check_ids.filtered(lambda c: c.point_id == point)
        self.assertEqual(len(checks), 2)
        failed = checks.filtered(lambda c: c.move_line_id.lot_id == lot2)
        (checks - failed).do_pass()
        failed.with_context(from_failure_form=True).do_fail()
        failed._move_to_failure_location(self.reject.id, 500)
        picking.move_ids.picked = True
        picking._action_done()
        self.assertEqual(self.env['stock.quant']._get_available_quantity(self.reel, self.reject, lot_id=lot2), 500,
                         "the failed reel in the reject location")
        self.assertTrue(picking.claim_quality_offered)
        failed.action_create_claim()
        claim = picking.claim_ids
        self.assertEqual((claim.claim_type, claim.line_ids.lot_id, claim.line_ids.qty_claimed), ('damage', lot2, 500))
        self.assertEqual(claim.line_ids.qty_net, 500, "no tolerance on damage")
        self.assertFalse(picking.claim_quality_offered)
        with self.assertRaises(ValidationError):  # one open claim per lot
            failed._create_claim()
        # sent back from the reject location: a vendor return of the receipt
        claim.action_submit()
        claim.action_return_goods()
        back = claim.return_picking_id
        self.assertEqual((back.location_id, back.location_dest_id.usage), (self.reject, 'supplier'))
        self.assertEqual(back.move_ids.origin_returned_move_id.move_line_ids.lot_id, lot2)
        self.assertEqual(back.move_ids.purchase_line_id, order.order_line)
        back.move_ids.picked = True
        back._action_done()
        self.assertEqual(order.order_line.qty_received, 500)

    def test_settle_credit_note(self):
        order = self._po(self.paper, 20000, price=0.7)
        picking = self._receive_short(order, 19850)
        claim = self.env['purchase.supplier.claim'].browse(picking.action_create_shortage_claim()['res_id'])
        mails = self.env['mail.mail'].search([])
        claim.action_submit()
        self.assertEqual(claim.state, 'submitted')
        mail = self.env['mail.mail'].search([]) - mails
        self.assertIn(self.vendor, mail.recipient_ids)
        self.assertTrue(mail.attachment_ids, "the claim PDF")
        settle = self.env['purchase.supplier.claim.settle'].with_user(self.buyer).create(
            {'claim_id': claim.id, 'settlement_type': 'credit_note'})
        self.assertAlmostEqual(settle.amount, 35)
        settle.amount = 30
        settle.action_confirm()
        refund = claim.credit_note_id
        self.assertEqual((claim.state, claim.settled_amount, refund.move_type), ('settled', 30, 'in_refund'))
        self.assertAlmostEqual(refund.amount_total, 30)
        self.assertEqual((refund.partner_id, refund.invoice_origin), (self.vendor, order.name))

    def test_settle_replacement(self):
        order = self._po(self.paper, 20000, price=0.7)
        picking = self._receive_short(order, 19850)
        claim = self.env['purchase.supplier.claim'].browse(picking.action_create_shortage_claim()['res_id'])
        claim.action_submit()
        claim._settle('replacement', price='zero')
        replacement = claim.replacement_po_id
        self.assertEqual((replacement.state, replacement.partner_id, replacement.claim_origin_id), ('draft', self.vendor, claim))
        self.assertEqual((replacement.order_line.product_qty, replacement.order_line.price_unit), (50, 0))

    def test_rejected_needs_a_reason(self):
        order = self._po(self.paper, 1000)
        self._receive_short(order, 1000)
        claim = self.env['purchase.supplier.claim'].browse(order.action_create_claim()['res_id'])
        claim.line_ids = [Command.create({'product_id': self.paper.id, 'qty_claimed': 10, 'price_unit': 2})]
        claim.action_submit()
        with self.assertRaises(Exception):
            claim._settle('rejected')
        claim._settle('rejected', comment='Not proven')
        self.assertEqual(claim.state, 'rejected')

    def test_portal_access_and_reply(self):
        portal_group = self.env.ref('base.group_portal')
        supplier_a = self.env['res.users'].create({
            'name': 'Mill A user', 'login': 'mill_a', 'partner_id': self.vendor.id,
            'group_ids': [Command.set(portal_group.ids)]})
        supplier_b = self.env['res.users'].create({
            'name': 'Mill B user', 'login': 'mill_b', 'partner_id': self.other_vendor.id,
            'group_ids': [Command.set(portal_group.ids)]})
        order = self._po(self.paper, 1000)
        self._receive_short(order, 1000)
        claim = self.env['purchase.supplier.claim'].browse(order.action_create_claim()['res_id'])
        claim.line_ids = [Command.create({'product_id': self.paper.id, 'qty_claimed': 10, 'price_unit': 2})]
        with self.assertRaises(AccessError):
            claim.with_user(supplier_a).check_access('read')  # draft: not on the portal
        claim.action_submit()
        claim.with_user(supplier_a).check_access('read')
        with self.assertRaises(AccessError):
            claim.with_user(supplier_b).check_access('read')
        self.assertFalse(self.env['purchase.supplier.claim'].with_user(supplier_b).search([('id', '=', claim.id)]))
        mails = self.env['mail.mail'].search([])
        claim.with_user(supplier_a)._register_reply('propose', 15.0, 'Half of it', by_portal=True)
        self.assertEqual((claim.state, claim.supplier_response, claim.supplier_amount), ('supplier_replied', 'propose', 15))
        self.assertIn(self.buyer.partner_id, (self.env['mail.mail'].search([]) - mails).recipient_ids)
        self.assertEqual(self.vendor.claim_count, 1)

    def test_create_claim_after_receipt_only(self):
        """Create Claim waits for the goods: nothing received, no claim"""
        order = self._po(self.paper, 1000)
        self.assertFalse(order.claim_goods_received)
        with self.assertRaises(UserError):
            order.action_create_claim()
        self._receive_short(order, 1000)
        order.invalidate_recordset(['claim_goods_received'])
        self.assertTrue(order.claim_goods_received)
        self.assertTrue(order.action_create_claim()['res_id'])


@tagged('post_install', '-at_install')
class TestClaimPortalReply(HttpCase):
    """The supplier's claim page: buttons, one reply, then its status"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vendor = cls.env['res.partner'].create({'name': 'Portal Mill', 'email': 'portal.mill@example.com'})
        cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Portal Mill', 'login': 'portal_mill', 'password': 'portal_mill', 'partner_id': cls.vendor.id,
            'group_ids': [Command.set(cls.env.ref('base.group_portal').ids)]})
        product = cls.env['product.product'].create({'name': 'Portal liner', 'type': 'consu'})
        buyer = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Portal Buyer', 'login': 'portal_buyer', 'email': 'portal.buyer@example.com',
            'group_ids': [Command.set(cls.env.ref('purchase.group_purchase_user').ids)]})
        cls.order = cls.env['purchase.order'].create({
            'partner_id': cls.vendor.id, 'user_id': buyer.id,
            'order_line': [Command.create({'product_id': product.id, 'product_qty': 100, 'price_unit': 2})]})
        cls.order.button_confirm()
        cls.claim = cls.env['purchase.supplier.claim'].create({
            'purchase_id': cls.order.id, 'claim_type': 'damage', 'user_id': buyer.id,
            'line_ids': [Command.create({'product_id': product.id, 'qty_claimed': 10, 'price_unit': 2})]})
        cls.claim.action_submit()
        cls.url = '/my/claims/%s' % cls.claim.id

    def setUp(self):
        super().setUp()
        self.authenticate('portal_mill', 'portal_mill')

    def _page(self):
        page = self.url_open(self.url)
        self.assertEqual(page.status_code, 200)
        return page.text

    def _reply(self, response, **data):
        page = self.url_open(self.url + '/reply', data={
            'csrf_token': self.csrf_token(), 'access_token': self.claim.access_token,
            'response': response, **data})
        self.assertEqual(page.status_code, 200)
        self.claim.invalidate_recordset()
        return page.text

    def _replies(self):
        """The replies noted in the chatter and the emails to the buyer"""
        notes = self.claim.message_ids.filtered(lambda m: "Supplier's reply" in (m.body or ''))
        template = self.env.ref('standardmh_purchase_claim.mail_template_claim_replied')
        mails = self.claim.message_ids.filtered(lambda m: 'Email <b>%s</b>' % template.name in (m.body or ''))
        return len(notes), len(mails)

    def test_accept_once(self):
        """One click accepts. The page shows it, without the buttons; nothing changes it any more"""
        page = self._page()
        self.assertIn('id="claim_reply"', page)
        self.assertIn('Waiting for your reply', page)
        self.assertNotIn('type="radio"', page)
        page = self._reply('accept')
        self.assertRecordValues(self.claim, [{
            'state': 'supplier_replied', 'supplier_response': 'accept', 'supplier_amount': 20}])
        date, replies = self.claim.supplier_reply_date, self._replies()
        self.assertEqual(replies, (1, 1))
        self.assertIn('your reply was sent', page)
        for page in (page, self._page()):
            self.assertIn('id="claim_replied"', page)
            self.assertIn('badge text-bg-success', page)
            self.assertNotIn('id="claim_reply"', page)
            self.assertNotIn('/reply"', page, "no form left")
        # the order's page: the status in its list of claims
        self.assertIn('>Accepted</span>', self.url_open('/my/purchase/%s' % self.order.id).text)
        # the same click again, and pages opened before
        for response, data in (('accept', {}), ('reject', {'comment': 'Changed my mind'}), ('propose', {'amount': '5'})):
            page = self._reply(response, **data)
            self.assertIn('id="claim_replied"', page)
            self.assertRecordValues(self.claim, [{
                'state': 'supplier_replied', 'supplier_response': 'accept', 'supplier_amount': 20,
                'supplier_comment': False, 'supplier_reply_date': date}])
            self.assertEqual(self._replies(), replies)
        with self.assertRaises(UserError):
            self.claim._register_reply('reject', comment='Changed my mind', by_portal=True)

    def test_reject_needs_a_reason(self):
        page = self._reply('reject')
        self.assertIn('Give the reason of the rejection.', page)
        self.assertEqual(self.claim.state, 'submitted')
        page = self._reply('reject', comment='Weighed in full at the port')
        self.assertRecordValues(self.claim, [{'state': 'supplier_replied', 'supplier_response': 'reject', 'supplier_amount': 0}])
        self.assertIn('badge text-bg-danger', page)
        self.assertIn('Weighed in full at the port', page)
        self.assertNotIn('id="claim_reply"', page)

    def test_propose_then_the_buyer(self):
        """A proposal is final for the supplier too. The buyer records what is agreed after it, or sends
        the claim again for a new reply"""
        self._reply('propose')
        self.assertEqual(self.claim.state, 'submitted', "no amount")
        page = self._reply('propose', amount='12.5', comment='Half of it')
        self.assertRecordValues(self.claim, [{'supplier_response': 'propose', 'supplier_amount': 12.5}])
        self.assertIn('12.50', page)
        self.assertNotIn('id="claim_reply"', page)
        self.env['purchase.supplier.claim.reply'].create({
            'claim_id': self.claim.id, 'response': 'propose', 'amount': 15}).action_confirm()
        self.assertEqual(self.claim.supplier_amount, 15)
        self.assertIn('15.00', self._page())
        # sent again: one new reply
        self.claim.action_cancel()
        self.assertNotIn('id="claim_reply"', self._page())
        self.claim.action_draft()
        self.claim.action_submit()
        page = self._page()
        self.assertIn('id="claim_reply"', page)
        self.assertNotIn('id="claim_replied"', page, "the reply to the claim before")
        self._reply('accept')
        self.assertRecordValues(self.claim, [{'supplier_response': 'accept', 'supplier_amount': 20}])
        self.assertNotIn('id="claim_reply"', self._page())
