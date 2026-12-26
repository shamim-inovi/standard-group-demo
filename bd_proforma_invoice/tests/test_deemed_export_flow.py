import io
from datetime import timedelta

from PIL import Image

from odoo import fields
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tools.binary import BinaryBytes

from .test_proforma_invoice import ProformaCommon


def _file(fmt):
    buffer = io.BytesIO()
    Image.new('RGB', (40, 20), 'white').save(buffer, fmt)
    return BinaryBytes(buffer.getvalue(), filename='file.' + fmt.lower())


@tagged('post_install', '-at_install')
class TestDeemedExportFlow(ProformaCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer.sale_type = 'deemed_export'
        # deliveries in one step (a database may deliver in 2 or 3: pick, pack, ship)
        cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)]).delivery_steps = 'ship_only'
        cls.pdf = _file('PDF')
        cls.png = _file('PNG')

    def _keys(self, record):
        return sorted(record.activity_ids.mapped('deemed_doc_key'))

    def _deliver(self, order, quantity):
        picking = order.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel'))
        picking.move_ids.write({'quantity': quantity, 'picked': True})
        picking._action_done()
        return picking

    def test_sale_type_default(self):
        self.assertEqual(self._order().sale_type, 'deemed_export')
        local = self.env['res.partner'].create({'name': 'Local Shop'})
        order = self._order(partner_id=local.id)
        self.assertEqual(order.sale_type, 'local')
        self.assertFalse(order.activity_ids)
        # changed to deemed export: the PO asked for; back to local: no more
        order.sale_type = 'deemed_export'
        self.assertEqual(self._keys(order), ['customer_po'])
        order.sale_type = 'local'
        self.assertFalse(order.activity_ids)

    def test_flow(self):
        order = self._order(lc_open_days=7)
        self.assertEqual(self._keys(order), ['customer_po'])
        order.write({'client_order_ref': 'APX-PO-5521', 'customer_po_file': self.pdf})
        self.assertFalse(order.activity_ids, "the PO uploaded: its activity done")
        order.action_generate_pi()
        lc = order.export_lc_id
        self.assertFalse(order.activity_ids, "the LC's documents are asked for on the LC")
        lc_activity = lc.activity_ids
        self.assertEqual(lc_activity.deemed_doc_key, 'btb_lc')
        self.assertEqual(lc_activity.date_deadline, order.pi_date + timedelta(days=7))
        lc.lc_file = self.pdf
        self.assertEqual(self._keys(lc), ['ud'])
        lc.write({'ud_number': 'UD-1/2026', 'ud_file': self.pdf})
        self.assertEqual(self._keys(lc), ['up'])

        order.action_confirm()
        self.assertEqual(lc.export_status, 'pending')
        # three deliveries of the 10,000 pcs, then one invoice
        for quantity in (4000, 3000, 3000):
            self._deliver(order, quantity)
        self.assertEqual(order.delivery_status, 'full')
        self.assertEqual(len(order._export_deliveries()), 3)
        invoice = order._create_invoices()
        invoice.action_post()
        self.assertEqual(self._keys(invoice), ['mushok'])
        self.assertIn('%s: Mushok 6.3 of %s' % (order.name, invoice.name), lc.export_missing)
        self.assertIn('UP Copy', lc.export_missing)
        with self.assertRaises(UserError):
            lc.action_send_documents()

        lc.write({'up_number': 'UP-77/2026', 'up_date': fields.Date.today(),
                     'up_file': self.png, 'up_filename': 'UP-77.png'})
        self.assertFalse(lc.activity_ids)
        lc_copies = lc.message_ids.attachment_ids
        self.assertEqual(sorted(lc_copies.mapped('name')), ['LC Copy', 'UP-77.png'])
        # each document uploaded: a copy in the order's chatter too (a file of the order, for Documents),
        # the same content once (the PO, the LC and the UD here are the same PDF)
        copies = order.message_ids.attachment_ids
        self.assertEqual(sorted(copies.mapped('name')), ['Customer PO', 'UP-77.png'])
        self.assertFalse(copies.filtered('res_field'))
        self.assertEqual(bytes(copies.filtered(lambda a: a.name == 'UP-77.png').raw), bytes(self.png))
        if 'order_documents_folder_id' in order._fields:  # Order Document Folders installed
            documents = self.env['documents.document'].search(
                [('folder_id', '=', order.order_documents_folder_id.id)])
            self.assertEqual(sorted(documents.mapped('name')), ['Customer PO', 'UP-77.png'])
        # Mushok generated here (numbered), then a PDF in place of the test-mode html
        invoice.action_generate_mushok()
        self.assertRegex(invoice.mushok_number, r'^MUSHOK/\d{4}/\d{5}$')
        self.assertFalse(invoice.activity_ids)
        self.assertIn('generated', str(invoice.message_ids[:1].body))
        self.assertEqual(len(invoice.message_ids[:1].attachment_ids), 1)
        invoice.write({'mushok_file': self.pdf, 'mushok_filename': 'Mushok signed.pdf'})
        self.assertEqual(invoice.message_ids[:1].attachment_ids.name, 'Mushok signed.pdf')
        self.assertEqual(lc.export_status, 'ready')
        self.assertEqual(order.export_status, 'ready', "the order shows its LC's status")

        names = [name for name, __ in lc._export_document_parts()]
        self.assertEqual(names[:5], ['Proforma Invoice', 'Customer PO', 'LC Copy', 'UD Copy', 'UP Copy'])
        self.assertEqual(len([n for n in names if n.startswith('Delivery Challan')]), 3)
        self.assertEqual(len([n for n in names if n.startswith('Packing List')]), 3)
        self.assertIn('Invoice %s' % invoice.name, names)
        self.assertEqual(names[-1], 'Mushok 6.3 of %s' % invoice.name)
        self.assertEqual(len(names), 13)

        self._send(lc)
        self.assertEqual(lc.export_status, 'sent')
        self.assertTrue(bytes(lc.export_documents_id.raw).startswith(b'%PDF'))

        # the buyer counts 9,800 pcs: an amendment, then sent again and accepted
        self._answer(lc, 'amendment', reason='Challan 2: 2,800 pcs received')
        self.assertEqual(lc.export_status, 'amendment')
        self.assertEqual(lc.amendment_reason, 'Challan 2: 2,800 pcs received')
        self._send(lc)
        self.assertEqual(lc.export_status, 'sent')
        accepted_on = fields.Date.today()
        self._answer(lc, 'accepted', acceptance_date=accepted_on)
        self.assertEqual(lc.export_status, 'accepted')
        last_challan = max(order._export_deliveries().mapped('date_done')).date()
        self.assertEqual(lc.maturity_date, last_challan + timedelta(days=120), "tenor from the challan date")

        self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoice.ids).create({})._create_payments()
        self.assertEqual(lc.export_status, 'paid')

    def _send(self, lc):
        action = lc.action_send_documents()
        composer = self.env['mail.compose.message'].with_context(action['context']).browse(action['res_id'])
        self.assertTrue(composer.attachment_ids)
        composer.action_send_mail()

    def _answer(self, lc, mode, **vals):
        action = getattr(lc, 'action_export_accepted' if mode == 'accepted' else 'action_export_amendment')()
        self.env[action['res_model']].with_context(action['context']).create(vals).action_apply()

    def test_mushok_report(self):
        order = self._order()
        order.action_confirm()
        self._deliver(order, 10000)
        invoice = order._create_invoices()
        invoice.action_post()
        lines = invoice._mushok_lines()
        self.assertEqual(lines[0]['quantity'], 10000)
        self.assertEqual(lines[0]['vat_rate'], 0, "a deemed export is zero-rated")
        html = self.env['ir.actions.report']._render_qweb_html(
            'bd_proforma_invoice.action_report_mushok_63', invoice.ids)[0].decode()
        self.assertIn('Mushok-6.3', html)
        self.assertIn('Tax Invoice', html)
        self.assertIn('In words (%s)' % self.company.currency_id.name, html)
        self.assertIn('10,000', html)
        self.assertNotIn('10,000.0', html, "a whole quantity without decimals")
        # the vehicle: from the delivery; no BIN, no Mushok
        order.picking_ids.bd_vehicle = 'Covered Van, Dhaka Metro-U 11-2233'
        self.env.user.function = 'Commercial Manager'
        self.customer.vat = False
        with self.assertRaises(UserError):
            invoice.action_generate_mushok()
        with self.assertRaises(UserError):
            self.env['ir.actions.report']._render_qweb_html('bd_proforma_invoice.action_report_mushok_63', invoice.ids)
        self.customer.vat = '000987654-0202'
        invoice.action_generate_mushok()
        self.assertEqual(invoice.mushok_vehicle, 'Covered Van, Dhaka Metro-U 11-2233')
        html = self.env['ir.actions.report']._render_qweb_html(
            'bd_proforma_invoice.action_report_mushok_63', invoice.ids)[0].decode()
        self.assertIn('Commercial Manager', html)

    def test_mushok_per_invoice(self):
        """Partial deliveries invoiced one by one: one Mushok 6.3 each, its own number"""
        self.carton.invoice_policy = 'delivery'
        order = self._order()
        order.action_confirm()
        numbers = []
        for quantity in (4000, 6000):
            self._deliver(order, quantity)
            invoice = order._create_invoices()
            invoice.action_post()
            invoice.action_generate_mushok()
            numbers.append(invoice.mushok_number)
            invoice.action_generate_mushok()
            self.assertEqual(invoice.mushok_number, numbers[-1], "generated again: the same number")
        self.assertEqual(len(set(numbers)), 2)

    def test_zero_rated_and_maturity(self):
        """A deemed export takes the zero-rated tax; its maturity: the payment term's days
        from the acceptance when the term has no LC tenor"""
        vat15 = self.env['account.tax'].create({'name': 'Test VAT 15', 'amount': 15, 'type_tax_use': 'sale'})
        zero = self.env['account.tax'].create({'name': 'Test Zero-rated', 'amount': 0, 'type_tax_use': 'sale'})
        self.company.deemed_export_tax_id = zero
        self.carton.taxes_id = vat15
        local = self.env['res.partner'].create({'name': 'Local Shop'})
        order = self._order(partner_id=local.id)
        self.assertEqual(order.order_line.tax_ids, vat15)
        order.sale_type = 'deemed_export'
        self.assertEqual(order.order_line.tax_ids, zero)
        order.sale_type = 'local'
        self.assertEqual(order.order_line.tax_ids, vat15)
        term = self.env['account.payment.term'].create({
            'name': '90 Days', 'line_ids': [Command.create({'value': 'percent', 'value_amount': 100, 'nb_days': 90})]})
        order.payment_term_id = term
        lc = self.env['sale.export.lc']._open_for(order)
        lc.acceptance_date = fields.Date.to_date('2026-12-01')
        self.assertEqual(str(lc.maturity_date), '2027-03-01')

    def _render(self, report, records):
        return self.env['ir.actions.report']._render_qweb_html(report, records.ids)[0].decode()

    def test_mushok_language(self):
        """The Mushok 6.3 labels: Bangla and English by default, or one of them"""
        order = self._order()
        order.action_confirm()
        self._deliver(order, 10000)
        invoice = order._create_invoices()
        invoice.action_post()
        report = 'bd_proforma_invoice.action_report_mushok_63'
        self.assertEqual(self.company.mushok_language, 'both')
        html = self._render(report, invoice)
        self.assertIn('কর চালানপত্র', html)
        self.assertIn('Tax Invoice', html)
        self.assertIn('o_bd_bn', html)
        self.company.mushok_language = 'bn'
        html = self._render(report, invoice)
        self.assertIn('ক্রেতার বিআইএন', html)
        self.assertNotIn('BIN of the buyer', html)
        self.company.mushok_language = 'en'
        html = self._render(report, invoice)
        self.assertIn('BIN of the buyer', html)
        self.assertNotIn('কর চালানপত্র', html)

    def test_delivery_challan_packing_list(self):
        """Each delivery: a Delivery Challan and a Packing List, the goods counted in bundles
        (the product's packaging), weights and volume"""
        bundle = self.env['uom.uom'].create({
            'name': 'Bundle of 25 (test)', 'relative_factor': 25,
            'relative_uom_id': self.env.ref('uom.product_uom_unit').id})
        self.carton.write({'uom_ids': [Command.link(bundle.id)], 'weight': 0.2, 'volume': 0.02})
        order = self._order(client_order_ref='APX-PO-5521')
        order.action_confirm()
        order.export_lc_id.lc_number = 'LC-0099'
        picking = self._deliver(order, 4010)
        picking.write({'bd_vehicle': 'Covered Van, Dhaka Metro-U 11-2233', 'bd_driver': 'Karim 01711000000',
                       'bd_gross_weight': 830})
        line = picking._bd_doc_lines()[0]
        self.assertEqual((line['per_pack'], line['bundles'], line['loose']), (25, 160, 10))
        self.assertEqual(line['ordered'], 10000)
        self.assertAlmostEqual(line['net_weight'], 802)
        self.assertAlmostEqual(line['volume'], 80.2)

        html = self._render('bd_proforma_invoice.action_report_delivery_challan_bd', picking)
        for text in ('DELIVERY CHALLAN', picking.name, 'APX-PO-5521', 'LC-0099', '481910', '4,010',
                     '160 x 25', '10 loose', 'Karim 01711000000', 'Received By'):
            self.assertIn(text, html)
        html = self._render('bd_proforma_invoice.action_report_packing_list_bd', picking)
        for text in ('PACKING LIST', '160', '802.00', '830.00', '80.200'):
            self.assertIn(text, html)
        # no packaging: no bundles
        self.carton.uom_ids = [Command.clear()]
        self.assertEqual(picking._bd_doc_lines()[0]['bundles'], 0)

    def test_quantity_mismatch(self):
        """The buyer received less than delivered: its quantities recorded, the shortage in the
        amendment and in a draft credit note (to post before the documents go again)"""
        order = self._order()
        order.action_confirm()
        self._deliver(order, 10000)
        invoice = order._create_invoices()
        invoice.action_post()
        lc = order.export_lc_id
        lc.export_stage = 'sent'
        action = lc.action_export_amendment()
        wizard = self.env[action['res_model']].with_context(action['context']).create({'amendment_type': 'quantity'})
        self.assertEqual(wizard.line_ids.delivered_qty, 10000)
        self.assertEqual(wizard.line_ids.received_qty, 10000, "by default what was delivered")
        with self.assertRaises(UserError):
            wizard.action_apply()  # nothing short: Buyer Accepted instead
        wizard.line_ids.received_qty = 10001
        with self.assertRaises(UserError):
            wizard.action_apply()
        wizard.line_ids.received_qty = 9800
        self.assertEqual(wizard.line_ids.short_qty, 200)
        wizard.action_apply()

        self.assertEqual(lc.export_status, 'amendment')
        self.assertIn('short 200', lc.amendment_reason)
        self.assertEqual(lc.shortage_credit_note_ids, order.shortage_credit_note_ids)
        self.assertEqual(order.order_line.buyer_received_qty, 9800)
        self.assertEqual(order.order_line.buyer_short_qty, 200)
        refund = order.shortage_credit_note_ids
        self.assertEqual(refund.move_type, 'out_refund')
        self.assertEqual(refund.state, 'draft')
        self.assertEqual(refund.reversed_entry_id, invoice)
        self.assertEqual(refund.invoice_line_ids.quantity, 200)
        self.assertEqual(refund.invoice_line_ids.price_unit, 0.85)
        self.assertEqual(refund.currency_id, order.currency_id)
        self.assertEqual(order.invoice_status, 'invoiced', "the credit note does not reopen the order")
        self.assertIn('%s: Post the shortage credit note' % order.name, lc.export_missing)
        refund.action_post()
        self.assertNotIn('Post the shortage credit note', lc.export_missing or '')
        invoice.mushok_file = self.pdf
        names = [name for name, __ in lc._export_document_parts()]
        self.assertIn('Credit Note %s (short received)' % refund.name, names)

    def test_list_progress(self):
        """The orders list: delivered and invoiced so far, against the order"""
        self.carton.invoice_policy = 'delivery'
        order = self._order()
        self.assertFalse(order.delivery_progress, "a quotation: nothing shown")
        order.action_confirm()
        self.assertEqual(order.delivery_progress, '0 / 10,000')
        self.assertEqual(order.delivered_percent, 0)
        self._deliver(order, 4000)
        order.invalidate_recordset()
        self.assertEqual(order.delivery_progress, '4,000 / 10,000')
        self.assertEqual(order.delivered_percent, 40)
        order._create_invoices().action_post()
        order.invalidate_recordset()
        self.assertEqual(order.amount_invoiced, 3400)
        self.assertEqual(order.invoiced_percent, 40)
        self.assertIn('3,400.00', order.invoice_progress)
        self.assertIn('8,500.00', order.invoice_progress)

    def test_list_progress_sort(self):
        """Delivered is stored and sorts by the delivered percentage, not as text"""
        self.carton.invoice_policy = 'delivery'
        orders = self._order() | self._order()
        orders.action_confirm()
        self._deliver(orders[0], 4000)   # "4,000 / 10,000": 40 %
        self._deliver(orders[1], 500)    # "500 / 10,000": 5 % (after "4,000" as text)
        self.assertEqual(orders[1].delivery_progress, '500 / 10,000')
        found = self.env['sale.order'].search([('id', 'in', orders.ids)], order='delivery_progress')
        self.assertEqual(found.ids, orders[::-1].ids)
        found = self.env['sale.order'].search([('id', 'in', orders.ids)], order='delivery_progress desc')
        self.assertEqual(found.ids, orders.ids)
