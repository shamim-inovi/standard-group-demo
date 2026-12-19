from odoo.exceptions import UserError
from odoo.fields import Command

from .test_vendor_notifications import TestVendorNotifications


class TestProcurementRules(TestVendorNotifications):
    """The review of 4 Dec 2026: who accepts, the lowest offer, the CS closing the call, the
    score, the landed cost, the LC's payment term, the invitation email"""

    def test_officer_cannot_accept(self):
        rfp = self._approved_rfp()
        quotation = self._quote(rfp, self.vendors[0], 90)
        quotation.sudo().score = 8  # scored before recommending
        quotation.with_user(self.officer).action_recommend_quotations()
        with self.assertRaises(UserError):
            quotation.with_user(self.officer).action_accept_quotation()
        with self.assertRaises(UserError):
            quotation.with_user(self.officer).action_accept()

    def test_score_before_recommending(self):
        """The officer scores every quotation recommended first: none, or one of the selection
        not scored, and the recommendation is refused (the unscored ones named)"""
        rfp = self._approved_rfp()
        first = self._quote(rfp, self.vendors[0], 90)
        second = self._quote(rfp, self.vendors[1], 95)
        both = (first | second).with_user(self.officer)
        with self.assertRaises(UserError) as error:
            both.action_recommend_quotations()
        self.assertIn(first.name, str(error.exception))
        self.assertIn(second.name, str(error.exception))
        first.with_user(self.officer).score = 8
        with self.assertRaises(UserError) as error:
            both.action_recommend_quotations()
        self.assertIn(second.name, str(error.exception))
        self.assertNotIn(first.name, str(error.exception))
        self.assertEqual(rfp.state, 'approved', "not recommended, still open")
        self.assertFalse((first | second).filtered('recommended'))
        second.with_user(self.officer).score = 7
        both.action_recommend_quotations()
        self.assertEqual(rfp.state, 'recommendation')
        self.assertTrue(first.recommended and second.recommended)

    def test_recommended_only_after_recommending(self):
        """Once recommended: no Recommend button, a Recommended smart button lists those only,
        and the CS takes the recommended quotations only"""
        rfp = self._approved_rfp()
        first = self._quote(rfp, self.vendors[0], 90)
        second = self._quote(rfp, self.vendors[1], 95)
        self.assertFalse(rfp.action_view_all_rfq()['context']['vb_recommended'])
        self.assertEqual(rfp.vb_recommended_count, 0)
        first.sudo().score = 8
        first.with_user(self.officer).action_recommend_quotations()
        self.assertTrue(rfp.action_view_all_rfq()['context']['vb_recommended'], "Recommend hidden")
        self.assertEqual(rfp.vb_recommended_count, 1)
        action = rfp.action_view_recommended()
        self.assertEqual(self.env['purchase.order'].search(action['domain']), first)
        self.assertTrue(action['context']['vb_recommended'])
        # the CS: a non-recommended quotation selected is refused, named
        with self.assertRaises(UserError) as error:
            (first | second).with_user(self.officer).action_print_comparative_statement()
        self.assertIn(second.name, str(error.exception))
        self.assertEqual(rfp._cs_quotations(), first, "the requisition's CS: the recommended ones")

    def test_not_l1_needs_a_reason(self):
        rfp = self._approved_rfp()
        cheap = self._quote(rfp, self.vendors[0], 90)
        dear = self._quote(rfp, self.vendors[1], 95)
        self.assertTrue(cheap.is_l1)
        self.assertFalse(dear.is_l1)
        dear.sudo().score = 8  # scored before recommending
        dear.with_user(self.officer).action_recommend_quotations()
        action = dear.with_user(self.manager).action_accept_quotation()
        self.assertEqual(action['res_model'], 'supplies.accept.justification.wizard')
        self.assertEqual(rfp.state, 'recommendation', "not accepted yet")
        wizard = self.env['supplies.accept.justification.wizard'].with_user(self.manager).create({
            'order_id': dear.id, 'reason': 'Delivers 3 weeks earlier'})
        self.assertIn(cheap.name, wizard.lowest_text)
        wizard.action_accept()
        self.assertEqual(rfp.state, 'accepted')
        self.assertEqual(rfp.accept_justification, 'Delivers 3 weeks earlier')
        self.assertIn('Delivers 3 weeks earlier', str(rfp.message_ids.mapped('body')))

    def test_cs_after_the_recommendation(self):
        """The CS is printed once quotations are recommended; recommending closes the call"""
        rfp = self._approved_rfp()
        quotation = self._quote(rfp, self.vendors[0], 90)
        with self.assertRaises(UserError):
            quotation.with_user(self.officer).action_print_comparative_statement()
        quotation.sudo().score = 8  # scored before recommending
        quotation.with_user(self.officer).action_recommend_quotations()
        self.assertEqual(rfp.state, 'recommendation', "closed for quotations, recommended")
        self.env.registry['ir.actions.report']._render_qweb_pdf = lambda self, *a, **k: (b'%PDF-1.4 cs', 'pdf')
        try:
            action = quotation.with_user(self.officer).action_print_comparative_statement()
        finally:
            del self.env.registry['ir.actions.report']._render_qweb_pdf
        self.assertEqual(action['type'], 'ir.actions.act_url')

    def test_score_landed_cost_and_lc_term(self):
        self.env.company.write({'vb_insurance_percent': 1.0, 'vb_freight_percent': 5.0})
        cif = self.env['account.incoterms'].search([('code', '=', 'CIF')], limit=1)
        cfr = self.env['account.incoterms'].search([('code', '=', 'CFR')], limit=1)
        rfp = self._approved_rfp()
        first = self._quote(rfp, self.vendors[0], 100)
        second = self._quote(rfp, self.vendors[1], 100)
        first.write({'incoterm_id': cif.id, 'warrenty_period': 12, 'date_planned': '2099-01-10'})
        second.write({'incoterm_id': cfr.id, 'warrenty_period': 6, 'date_planned': '2099-03-10',
                      'lc_type': 'usance', 'lc_tenor_days': 30})
        self.assertAlmostEqual(second.amount_landed_cc, second.amount_total_cc * 1.01, places=2, msg="CFR: + insurance")
        self.assertAlmostEqual(first.amount_landed_cc, first.amount_total_cc, places=2)
        self.assertNotEqual(first.system_score, second.system_score, "price, delivery, LC and warranty count")
        self.assertIn('/45', first.system_score_detail)
        # the LC decides the payment term: usance 30 days
        self.assertEqual(max(second.payment_term_id.line_ids.mapped('nb_days')), 30)
        days45 = self.env['account.payment.term'].create({
            'name': '45 Days', 'line_ids': [Command.create({'value': 'percent', 'value_amount': 100, 'nb_days': 45})]})
        second.payment_term_id = days45
        self.assertEqual(max(second.payment_term_id.line_ids.mapped('nb_days')), 30, "no term against the LC")

    def test_invitation_link(self):
        rfp = self._approved_rfp()
        mails = self.env['mail.mail'].search([('subject', 'ilike', 'New Purchase Requisition Available %s' % rfp.rfp_number)])
        self.assertTrue(mails)
        self.assertIn('/my/supplies/%s' % rfp.rfp_number, mails[0].body_html)
        self.assertIn('Liner', mails[0].body_html)

    def test_ton_to_kg(self):
        """Bought in tonnes, stocked in kg: 20 t received as 20,000 kg"""
        if 'picking_ids' not in self.env['purchase.order']._fields:
            self.skipTest("receipts need purchase_stock (not a VendorBid dependency)")
        kg = self.env.ref('uom.product_uom_kgm')
        ton = self.env.ref('uom.product_uom_ton')
        reel = self.env['product.product'].create({'name': 'Reel', 'is_storable': True, 'uom_id': kg.id})
        order = self.env['purchase.order'].create({
            'partner_id': self.vendors[0].id,
            'order_line': [Command.create({'product_id': reel.id, 'product_qty': 20, 'uom_id': ton.id,
                                           'price_unit': 900})],
        })
        order.button_confirm()
        move = order.picking_ids.move_ids
        self.assertAlmostEqual(move.product_qty, 20000, msg='in the product unit (kg)')

    def test_import_no_vat(self):
        """A vendor abroad: no VAT on the order, the stock valued without it"""
        vat = self.env['account.tax'].create({'name': 'Test VAT 10 P', 'amount': 10, 'type_tax_use': 'purchase'})
        self.product.supplier_taxes_id = vat
        china = self.env.ref('base.cn')
        self.vendors[0].country_id = china
        self.vendors[1].country_id = self.env.company.country_id
        rfp = self._approved_rfp()
        imported = self._quote(rfp, self.vendors[0], 100)
        local = self._quote(rfp, self.vendors[1], 100)
        self.assertFalse(imported.order_line.tax_ids)
        self.assertEqual(imported.amount_total, imported.amount_untaxed)
        self.assertEqual(local.order_line.tax_ids, vat)

    def test_accepted_po_keeps_vendor_terms(self):
        """The purchase order made from a vendor's quotation keeps what the vendor gave: the team
        cannot change its prices, lines or terms (VendorBid 20.0.1.68.0); the receipt dates move"""
        rfp = self._approved_rfp()
        quotation = self._quote(rfp, self.vendors[0], 90)
        quotation.sudo().score = 8
        quotation.with_user(self.officer).action_recommend_quotations()
        quotation.with_user(self.manager).action_accept_quotation()
        self.assertIn(quotation.state, ('purchase', 'to approve'))
        self.assertTrue(quotation.vb_vendor_locked)
        order = quotation.with_user(self.manager)
        with self.assertRaises(UserError):
            order.order_line.price_unit = 80
        with self.assertRaises(UserError):
            order.order_line.product_qty = 5
        with self.assertRaises(UserError):
            order.lc_type = 'usance'
        with self.assertRaises(UserError):
            order.write({'order_line': [Command.create({'product_id': self.product.id, 'product_qty': 1})]})
        # the dates move with the receipts
        order.order_line.date_planned = order.order_line.date_planned
        self.assertEqual(quotation.order_line.price_unit, 90)
