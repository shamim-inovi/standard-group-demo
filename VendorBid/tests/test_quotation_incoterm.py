from odoo.fields import Command
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestQuotationIncoterm(HttpCase):
    """The vendor picks its Incoterm on the portal (the requisition's preferred one preselected);
    it shows on the Comparative Statement and stays on the PO when the quotation is accepted"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.fob = cls.env.ref('account.incoterm_FOB')
        cls.cfr = cls.env.ref('account.incoterm_CFR')
        cls.term = cls.env['account.payment.term'].create({'name': '90 days LC', 'line_ids': [
            Command.create({'value': 'percent', 'value_amount': 100, 'nb_days': 90})]})
        cls.category = cls.env['product.category'].create({'name': 'Kraft Paper'})
        cls.product = cls.env['product.product'].create({'name': 'Liner', 'categ_id': cls.category.id,
                                                      'supplier_taxes_id': [Command.clear()]})
        cls.vendor = cls.env['res.partner'].create({
            'name': 'Huaxin', 'email': 'huaxin@example.com', 'supplier_rank': 1,
            'product_category_id': cls.category.id,
        })
        cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Huaxin', 'login': 'huaxin_portal', 'password': 'huaxin_portal', 'email': 'huaxin@example.com',
            'partner_id': cls.vendor.id, 'group_ids': [Command.set([cls.env.ref('base.group_portal').id])],
        })
        cls.manager = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Manager', 'login': 'incoterm_manager', 'email': 'manager@example.com',
            'group_ids': [Command.set([cls.env.ref('base.group_user').id,
                                       cls.env.ref('purchase.group_purchase_manager').id,
                                       cls.env.ref('VendorBid.group_supplies_approver').id])],
        })
        cls.officer = cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Officer', 'login': 'incoterm_officer', 'email': 'officer@example.com',
            'group_ids': [Command.set([cls.env.ref('base.group_user').id,
                                       cls.env.ref('purchase.group_purchase_user').id,
                                       cls.env.ref('VendorBid.group_supplies_reviewer').id])],
        })
        # raised by the officer (who sees it), accepted by the manager (maker-checker)
        cls.rfp = cls.env['supplies.rfp'].with_user(cls.officer).create({
            'product_category_id': cls.category.id,
            'required_date': '2099-12-31',
            'incoterm_id': cls.cfr.id,
            'product_line_ids': [Command.create({'product_id': cls.product.id, 'product_qty': 10})],
        })
        cls.rfp = cls.rfp.with_user(cls.env.user)
        cls.rfp.write({'state': 'approved'})

    def test_portal_incoterm_to_po(self):
        self.authenticate('huaxin_portal', 'huaxin_portal')
        url = '/my/supplies/%s' % self.rfp.rfp_number
        page = self.url_open(url)
        self.assertEqual(page.status_code, 200)
        self.assertIn('id="vendorbid_incoterm"', page.text, "the Incoterm dropdown")
        self.assertIn('value="%s" selected' % self.cfr.id, page.text, "the requisition's preferred one preselected")
        self.assertIn('preferred Incoterm', page.text)
        self.assertIn('id="vendorbid_payment_term"', page.text)
        self.assertIn('90 days LC', page.text)

        line = self.rfp.product_line_ids
        prefix = 'line-%s-' % line.id
        self.url_open(url, data={
            'csrf_token': self.csrf_token(), 'rfp_id': self.rfp.id, 'incoterm_id': self.fob.id,
            prefix + 'product_id': self.product.id, prefix + 'product_qty': 10, prefix + 'name': 'Liner',
            prefix + 'price_unit': 90, prefix + 'delivery_charge': 0, prefix + 'tax': 0,
            'date_planned': '2099-12-01', 'warrenty_period': 0, 'notes': 'Shipped from Shenzhen',
            'payment_term_id': self.term.id, 'lc_type': 'usance', 'lc_tenor_days': 90,
        })
        quotation = self.rfp.rfq_ids
        self.assertEqual(len(quotation), 1)
        self.assertEqual(quotation.incoterm_id, self.fob, "the vendor's choice, not the preferred one")
        self.assertEqual(quotation.payment_term_id, self.term, "the payment terms picked")
        self.assertEqual((quotation.lc_type, quotation.lc_tenor_days), ('usance', 90))
        self.assertEqual(quotation._lc_label(), 'Usance LC, 90 days')

        # the vendor's quotation page shows it
        page = self.url_open('/my/supplies/rfq/%s' % quotation.name)
        self.assertIn('Incoterm:', page.text)
        self.assertIn('Usance LC, 90 days', page.text)

        # Comparative Statement
        html = self.env['ir.actions.report']._render_qweb_html(
            'VendorBid.action_report_comparative_statement', quotation.ids)[0]
        self.assertIn(b'Incoterm', html)
        self.assertIn(b'FOB', html)
        self.assertIn(b'Usance LC, 90 days', html)

        # accepted: the same Incoterm on the confirmed PO and on its bill
        quotation.sudo().score = 8  # scored before recommending
        quotation.with_user(self.officer).action_recommend_quotations()
        quotation.with_user(self.manager).action_accept()
        self.assertEqual(quotation.state, 'purchase')
        self.assertEqual(quotation.incoterm_id, self.fob)
        self.assertEqual(quotation.payment_term_id, self.term)
        self.assertEqual(quotation._prepare_invoice()['invoice_incoterm_id'], self.fob.id)
