from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tests import TransactionCase, tagged


class ProformaCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bd = cls.env.ref('base.bd')
        cls.usd = cls.env.ref('base.USD')
        cls.usd.active = True
        cls.company = cls.env.company
        cls.company.write({
            'country_id': cls.bd.id,
            'vat': '000123456-0101',
            'bd_bond_license': '123/CUS/SBW/2020',
            'bd_erc': 'RA-0123456',
            'factory_address': 'Plot 7, BSCIC\nTongi, Gazipur',
        })
        if not cls.company.external_report_layout_id:
            cls.company.external_report_layout_id = cls.env.ref('web.external_layout_standard')
        cls.company_bank = cls.env['res.partner.bank'].create({
            'partner_id': cls.company.partner_id.id,
            'account_number': '1501202345678001',
            'bank_name': 'BRAC Bank PLC',
            'branch_name': 'Gulshan Branch',
            'routing_number': '060261726',
            'bank_bic': 'BRAKBDDH',
            'city': 'Dhaka',
        })
        cls.company.lc_advising_bank_id = cls.company_bank
        cls.docs = cls.env.ref('bd_proforma_invoice.lc_document_delivery_challan') \
            | cls.env.ref('bd_proforma_invoice.lc_document_commercial_invoice')
        cls.customer = cls.env['res.partner'].create({
            'name': 'Apex Garments Ltd',
            'is_company': True,
            'country_id': cls.bd.id,
            'vat': '000987654-0202',
            'bd_bond_license': '456/CUS/SBW/2021',
        })
        cls.customer_bank = cls.env['res.partner.bank'].create({
            'partner_id': cls.customer.id,
            'account_number': '0011223344',
            'bank_name': 'Dutch-Bangla Bank PLC',
            'branch_name': 'Motijheel Branch',
            'bank_bic': 'DBBLBDDH',
        })
        cls.customer.write({'lc_opening_bank_id': cls.customer_bank.id, 'lc_document_ids': [Command.set(cls.docs.ids)]})
        cls.term = cls.env['account.payment.term'].create({
            'name': 'LC 120 days',
            'lc_type': 'usance',
            'lc_tenor_days': 120,
            'lc_tenor_basis': 'challan',
        })
        cls.carton = cls.env['product.template'].create({
            'name': 'Export Carton',
            'type': 'consu',
            'list_price': 1.25,
            'taxes_id': [Command.clear()],  # not the company's default VAT
        }).product_variant_id
        cls.carton.hs_code = '481910'
        cls.pricelist = cls.env['product.pricelist'].create({'name': 'USD', 'currency_id': cls.usd.id})

    def _order(self, **vals):
        return self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'pricelist_id': self.pricelist.id,
            'payment_term_id': self.term.id,
            'order_line': [Command.create({'product_id': self.carton.id, 'product_uom_qty': 10000, 'price_unit': 0.85})],
            **vals,
        })



@tagged('post_install', '-at_install')
class TestProformaInvoice(ProformaCommon):

    def test_identifiers(self):
        """BIN is the Tax ID, the others are Odoo 20 additional identifiers"""
        self.assertEqual(self.company.partner_id.additional_identifiers.get('BD_BOND'), '123/CUS/SBW/2020')
        self.assertEqual(self.company.partner_id.additional_identifiers.get('BD_ERC'), 'RA-0123456')
        self.assertEqual(self.customer.bd_bond_license, '456/CUS/SBW/2021')
        self.assertEqual(self.bd.vat_label, 'BIN')
        self.assertIn('BD_ERC', self.customer.available_additional_identifiers_metadata)
        self.customer.bd_bond_license = False
        self.assertNotIn('BD_BOND', self.customer.additional_identifiers or {})
        # a contact of the customer shares its LC defaults
        contact = self.env['res.partner'].create({'name': 'Merchandiser', 'parent_id': self.customer.id})
        self.assertEqual(contact.lc_opening_bank_id, self.customer_bank)
        self.assertEqual(contact.lc_document_ids, self.docs)

    def test_routing_number(self):
        with self.assertRaises(ValidationError):
            self.company_bank.routing_number = '12345'

    def test_hs_code(self):
        order = self._order()
        self.assertEqual(order.order_line.hs_code, '481910')

    def test_defaults_and_pi(self):
        order = self._order()
        self.assertEqual(order.lc_opening_bank_id, self.customer_bank)
        self.assertEqual(order.lc_advising_bank_id, self.company_bank)
        self.assertEqual(order.lc_document_ids, self.docs)
        self.assertEqual(order.country_of_origin_id, self.bd)
        self.assertEqual(order.currency_id, self.usd)

        action = order.action_generate_pi()
        # the kept PDF, downloaded as a report (the form reloads after: the PI shows at once)
        self.assertEqual(action['type'], 'ir.actions.report')
        self.assertEqual(action['report_name'], 'bd_proforma_invoice.report_pi_version')
        self.assertEqual(action['context']['active_ids'], order.pi_version_ids.ids)
        self.assertEqual(order.pi_version_ids.version, 1)
        self.assertEqual(order.pi_date, fields.Date.context_today(order))
        self.assertRegex(order.pi_number, r'^PI/%d/\d{4}$' % order.pi_date.year)
        number = order.pi_number
        order.action_generate_pi()
        self.assertEqual(order.pi_number, number, "a PI keeps its number")
        other = self._order()
        other.action_generate_pi()
        self.assertNotEqual(other.pi_number, number)
        self.assertFalse(order.copy().pi_number)

    def test_terms(self):
        order = self._order(lc_open_days=7, delivery_lead_days=30, lc_tolerance=5.0,
                            export_lc_number='EXP-LC-778', ud_number='UD-12/2026', partial_delivery=False)
        texts = [t for t, _items in order._get_pi_terms()]
        self.assertIn('Payment by irrevocable local back-to-back LC, 120 days deferred from the delivery challan date.', texts)
        self.assertIn('The LC is to be opened within 7 days from the PI date.', texts)
        self.assertIn('Delivery within 30 days of receipt of the LC.', texts)
        self.assertIn('Partial delivery not allowed.', texts)
        self.assertIn('Tolerance: 5% more or less in quantity and value is acceptable.', texts)
        self.assertIn('Export LC / Contract No: EXP-LC-778.', texts)
        self.assertIn('UD No: UD-12/2026.', texts)
        self.assertIn(('Documents required for negotiation:', ['Delivery Challan', 'Commercial Invoice']),
                      order._get_pi_terms())
        # only the filled ones
        bare = self._order(payment_term_id=False, country_of_origin_id=False, lc_document_ids=[Command.clear()])
        bare_texts = [t for t, _items in bare._get_pi_terms()]
        self.assertFalse([t for t in bare_texts if 'Payment' in t or 'within' in t or 'Tolerance' in t
                          or 'Country' in t or 'UD' in t or 'Documents' in t])
        self.term.lc_type = 'sight'
        self.assertIn('Payment by irrevocable local back-to-back LC at sight.', [t for t, _i in order._get_pi_terms()])

    def test_report(self):
        order = self._order(end_buyer_id=self.env['res.partner'].create({'name': 'H&M Hennes'}).id,
                            lc_tolerance=5.0)
        order.action_generate_pi()
        html = self.env['ir.actions.report']._render_qweb_html(
            'bd_proforma_invoice.action_report_proforma_invoice_bd', order.ids)[0].decode()
        for text in ['PROFORMA INVOICE', order.pi_number, 'Apex Garments Ltd', '000987654-0202',
                     '456/CUS/SBW/2021', 'ERC: RA-0123456', 'Tongi, Gazipur', '481910',
                     'Dutch-Bangla Bank PLC', '060261726', 'BRAKBDDH', 'Unit Price (USD)',
                     '8,500.00', 'Eight thousand, five hundred dollars only.', 'Authorized Signatory', 'H&amp;M Hennes',
                     'Tolerance: 5%', 'LC must mention', 'Bond License:', 'SWIFT:', 'Place of delivery:',
                     'Delivery date:']:
            self.assertIn(text, html)
        self.assertNotIn('(DRAFT)', html)
        # the delivery charge: a line, not counted in the total quantity
        delivery = self.env['product.product'].create({'name': 'Delivery', 'type': 'service'})
        self.env['sale.order.line'].create({'order_id': order.id, 'product_id': delivery.id, 'product_uom_qty': 1,
                                            'price_unit': 10, 'is_delivery': True})
        html = self.env['ir.actions.report']._render_qweb_html(
            'bd_proforma_invoice.action_report_proforma_invoice_bd', order.ids)[0].decode()
        self.assertIn('10,000.00', html)
        self.assertNotIn('10,001', html)

    def test_views(self):
        """The views load"""
        for model in ('sale.order', 'res.partner', 'res.company', 'res.partner.bank', 'account.payment.term',
                      'lc.required.document'):
            self.env[model].get_views([(False, 'form'), (False, 'list')])

    # ---- Master PI and back-to-back LC ------------------------------------------------------

    def test_master_pi(self):
        """Several orders of one customer: one PI, their lines under a heading per order"""
        first = self._order(client_order_ref='PO-A', ud_number='UD-1', ud_date=fields.Date.today())
        second = self._order(client_order_ref='PO-B', ud_number='UD-2')
        orders = first | second
        action = orders.action_create_master_pi()
        pi = self.env['sale.master.pi'].browse(action['res_id'])
        self.assertTrue(pi.pi_number.startswith('PI/'))
        self.assertEqual(pi.order_ids, orders)
        self.assertEqual(orders.master_pi_id, pi)
        # each order opens its Master PI (smart button)
        for order in orders:
            view = order.action_view_master_pi()
            self.assertEqual((view['res_model'], view['res_id']), ('sale.master.pi', pi.id))
        self.assertEqual(pi.partner_id, self.customer)
        self.assertAlmostEqual(pi.amount_total, first.amount_total + second.amount_total)
        # the Order Lines tab: the goods of both orders
        self.assertEqual(pi.line_ids, orders.order_line.filtered(lambda l: not l.display_type))
        self.assertEqual(pi.line_ids.order_id, orders)
        self.env['sale.master.pi'].get_views([(False, 'form')])
        self.assertEqual(pi._get_pi_header()['your_ref'], 'PO-A, PO-B')
        self.assertEqual([g[0].split(' ')[0] for g in pi._get_pi_line_groups()], [first.name, second.name])
        terms = ' '.join(text for text, _items in pi._get_pi_terms())
        self.assertIn('UD-1', terms)
        self.assertIn('UD-2', terms)
        html = self.env['ir.actions.report']._render_qweb_html(
            'bd_proforma_invoice.action_report_master_pi_bd', pi.ids)[0].decode()
        self.assertIn(pi.pi_number, html)
        self.assertIn(first.name, html)
        self.assertIn(second.name, html)
        # the LC terms: the first order's; set on the Master PI, every order's
        self.assertEqual(pi.partial_delivery, first.partial_delivery)
        self.assertEqual(pi.lc_document_ids, first.lc_document_ids)
        pi.write({'lc_tolerance': 5, 'lc_open_days': 10, 'lc_expiry_date': '2027-03-31', 'partial_delivery': False})
        self.assertEqual(orders.mapped('lc_tolerance'), [5, 5])
        self.assertEqual(orders.mapped('lc_open_days'), [10, 10])
        self.assertEqual(set(orders.mapped('partial_delivery')), {False})
        self.assertEqual(str(second.lc_expiry_date), '2027-03-31')
        # the documents to the buyer: the Master PI, not the order's own PI
        lc = self.env['sale.export.lc']._open_for(first)
        self.assertEqual(lc.order_ids, orders)
        self.assertEqual(lc._export_document_parts()[0][0], 'Master PI %s' % pi.pi_number)
        # Send PI: the composer on the Master PI, to the customer, its PDF attached
        action = pi.action_send_pi()
        composer = self.env['mail.compose.message'].browse(action['res_id'])
        self.assertIn(pi.pi_number, composer.subject)
        self.assertEqual(composer.partner_ids, pi.partner_id)
        self.assertEqual(len(composer.attachment_ids), 1)
        self.assertIn(first.name, str(composer.body))
        composer.action_send_mail()
        self.assertEqual(pi.message_ids[:1].attachment_ids.res_model, 'sale.master.pi')
        # once only
        with self.assertRaises(UserError):
            first.action_create_master_pi()

    def test_master_pi_one_address(self):
        """A Master PI merges the orders of one delivery address only"""
        site = self.env['res.partner'].create({'name': 'Unit 2', 'type': 'delivery', 'parent_id': self.customer.id})
        other = self._order()
        other.partner_shipping_id = site
        first = self._order()
        first.partner_shipping_id = self.customer
        orders = first | other
        self.assertEqual(len(orders.partner_shipping_id), 2)
        with self.assertRaises(UserError):
            orders.action_create_master_pi()

    def test_master_pi_one_customer(self):
        other = self.env['res.partner'].create({'name': 'Other Garments'})
        orders = self._order() | self._order(partner_id=other.id)
        with self.assertRaises(UserError):
            orders.action_create_master_pi()
        with self.assertRaises(UserError):
            orders.action_record_btb_lc()

    def test_record_btb_lc(self):
        """One LC recorded on every selected order"""
        orders = self._order() | self._order()
        orders.action_create_master_pi()
        action = orders.action_record_btb_lc()
        wizard = self.env['sale.btb.lc.wizard'].with_context(action['context']).create({
            'btb_lc_number': 'BTB-0042',
            'btb_lc_date': fields.Date.today(),
            'lc_opening_bank_id': self.customer_bank.id,
            'btb_lc_amount': 1.0,
        })
        self.assertEqual(wizard.order_ids, orders)
        self.assertTrue(wizard.amount_note)  # 1.0 is not the orders' total
        wizard.btb_lc_amount = sum(orders.mapped('amount_total'))
        self.assertFalse(wizard.amount_note)
        wizard.action_apply()
        self.assertEqual(set(orders.mapped('btb_lc_number')), {'BTB-0042'})
        self.assertEqual(orders.master_pi_id.btb_lc_number, 'BTB-0042')

    def test_record_btb_lc_document(self):
        """The LC copy uploaded in the wizard is attached to every order and the Master PI"""
        orders = self._order() | self._order()
        orders.action_create_master_pi()
        action = orders.action_record_btb_lc()
        upload = self.env['ir.attachment'].create({
            'name': 'BTB-0043.pdf', 'raw': b'%PDF-1.4 LC copy',
            'res_model': 'sale.btb.lc.wizard', 'res_id': 0,
        })
        wizard = self.env['sale.btb.lc.wizard'].with_context(action['context']).create({
            'btb_lc_number': 'BTB-0043',
            'btb_lc_date': fields.Date.today(),
            'lc_attachment_ids': [fields.Command.set(upload.ids)],
        })
        wizard.action_apply()
        for record in [orders.export_lc_id, *orders, *orders.master_pi_id]:
            copy = self.env['ir.attachment'].search([
                ('res_model', '=', record._name), ('res_id', '=', record.id), ('name', '=', 'BTB-0043.pdf')])
            self.assertEqual(len(copy), 1, record.display_name)
            self.assertEqual(copy.raw.content if hasattr(copy.raw, 'content') else copy.raw, b'%PDF-1.4 LC copy')
            self.assertIn(copy, record.message_ids[:1].attachment_ids)
        if 'order_documents_folder_id' in orders._fields:  # Order Document Folders installed
            for order in orders:
                document = self.env['documents.document'].search([
                    ('folder_id', '=', order.order_documents_folder_id.id), ('name', '=', 'BTB-0043.pdf')])
                self.assertEqual(len(document), 1, order.name)

    # ---- PI versions ------------------------------------------------------------------------

    def test_pi_versions(self):
        """Each PI issued is kept (its PDF) with its version; Send PI emails the chosen one"""
        order = self._order()
        order.action_generate_pi()
        first = order.pi_version_ids
        self.assertEqual(first.version, 1)
        self.assertEqual(first.display_name, '%s v1' % order.pi_number)
        self.assertEqual(first.attachment_id.mimetype, 'application/pdf')
        self.assertTrue(first.attachment_id.raw.content)  # HTML in tests (no wkhtmltopdf)
        # downloaded: the PDF kept, not printed again
        report = self.env.ref('bd_proforma_invoice.action_report_pi_version')
        self.assertEqual(report.retrieve_attachment(first), first.attachment_id)
        # again, nothing changed: no new version, the same one printed
        order.action_generate_pi()
        order.action_new_pi_version()
        self.assertEqual(len(order.pi_version_ids), 1)
        self.assertTrue(first.content_hash)
        # the order changed: version 2, the same number
        order.order_line.product_uom_qty = 12000
        order.action_new_pi_version(note='Quantity revised')
        self.assertEqual(sorted(order.pi_version_ids.mapped('version')), [1, 2])
        second = order._latest_pi_version()
        self.assertEqual(second.version, 2)
        self.assertEqual(second.pi_number, order.pi_number)
        self.assertEqual(second.note, 'Quantity revised')
        self.assertAlmostEqual(second.amount_total, order.amount_total)
        self.assertNotAlmostEqual(first.amount_total, second.amount_total)
        # Generate PI again: a version only for a change of what the PI shows
        order.action_generate_pi()
        self.assertEqual(len(order.pi_version_ids), 2)
        order.client_order_ref = 'PO-REVISED'
        order.action_generate_pi()
        self.assertEqual(len(order.pi_version_ids), 3)
        order._latest_pi_version().unlink()
        html = self.env['ir.actions.report'].with_context(pi_version=2)._render_qweb_html(
            'bd_proforma_invoice.action_report_proforma_invoice_bd', order.ids)[0].decode()
        self.assertIn('v2', html)

        # Send PI: the latest by default, an older one can be chosen
        action = order.action_send_pi()
        wizard = self.env['sale.pi.send.wizard'].with_context(action['context']).create({})
        self.assertEqual(wizard.version_id, second)
        self.assertTrue(wizard.latest)
        wizard.version_id = first
        self.assertFalse(wizard.latest)
        action = wizard.action_continue()
        composer = self.env['mail.compose.message'].browse(action['res_id'])
        self.assertIn('v1', composer.subject)
        self.assertEqual(composer.attachment_ids.raw.content, first.attachment_id.raw.content)
        self.assertIn('v1', str(composer.body))
        composer._action_send_mail()
        message = order.message_ids.filtered(lambda m: m.attachment_ids)[:1]
        self.assertEqual(message.attachment_ids.raw.content, first.attachment_id.raw.content)
        self.assertEqual(first.attachment_id.res_model, 'sale.order.pi.version', "the version keeps its PDF")

    def test_pi_version_printed_details(self):
        """A new version for a change of anything the PI prints, also outside the order (company,
        banks, customer, product, terms); none for what it does not print"""
        contact = self.env['res.partner'].create({'name': 'Unit 2', 'parent_id': self.customer.id, 'type': 'delivery',
                                                  'street': 'Plot 1', 'country_id': self.bd.id})
        buyer = self.env['res.partner'].create({'name': 'H&M Hennes'})
        order = self._order(partner_shipping_id=contact.id, end_buyer_id=buyer.id, note='<p>Pack in bundles</p>',
                            commitment_date='2027-01-15 06:00:00')
        self.company.partner_id.write({'street': 'Road 1', 'city': 'Dhaka', 'phone': '+880 2 111'})
        order.action_generate_pi()
        logo = ('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==')
        printed = [
            (self.company, {'name': 'Standard Cartons PLC'}),
            (self.company, {'vat': '000123456-0199'}),
            (self.company, {'bd_bond_license': '999/CUS/SBW/2026'}),
            (self.company, {'bd_erc': 'RA-7777777'}),
            (self.company, {'factory_address': 'Plot 9, Gazipur'}),
            (self.company, {'street': 'Road 2'}),
            (self.company, {'phone': '+880 2 222'}),
            (self.company, {'logo': logo}),
            (self.company_bank, {'bank_bic': 'BRAKBDDHXXX'}),
            (self.company_bank, {'bank_name': 'BRAC Bank Limited'}),
            (self.company_bank, {'branch_name': 'Banani Branch'}),
            (self.company_bank, {'routing_number': '060261999'}),
            (self.company_bank, {'account_number': '1501202345678999'}),
            (self.company_bank, {'city': 'Chattogram'}),
            (self.customer_bank, {'bank_bic': 'DBBLBDDHXXX'}),
            (self.customer_bank, {'branch_name': 'Uttara Branch'}),
            (self.customer, {'name': 'Apex Garments PLC'}),
            (self.customer, {'street': 'House 5'}),
            (self.customer, {'vat': '000987654-0299'}),
            (self.customer, {'bd_bond_license': '777/CUS/SBW/2026'}),
            (contact, {'street': 'Plot 2'}),
            (buyer, {'name': 'H&M Group'}),
            (self.carton, {'hs_code': '4819.10.00'}),
            (self.carton.product_tmpl_id, {'name': 'Export Carton 5 Ply'}),
            (self.carton.uom_id, {'name': 'Pcs'}),
            (self.term, {'lc_tenor_days': 90}),
            (self.docs[0], {'name': 'Signed Delivery Challan'}),
            (order.order_line, {'price_unit': 0.86}),
            (order.order_line, {'name': 'Printed two colours'}),
            (order, {'note': '<p>Pack in bundles of 25</p>'}),
            (order, {'lc_tolerance': 5}),
        ]
        for record, vals in printed:
            version = order._latest_pi_version()
            record.write(vals)
            self.env.invalidate_all()  # as another click: Odoo caches the address in a transaction
            order.action_generate_pi()
            latest = order._latest_pi_version()
            self.assertEqual(latest.version, version.version + 1, "%s: %s" % (record, list(vals)))
            order.action_generate_pi()
            self.assertEqual(order._latest_pi_version(), latest, "again, nothing changed since")
        # not printed: no new version
        latest = order._latest_pi_version()
        for record, vals in [
            (self.carton, {'standard_price': 0.5}),
            (self.carton, {'weight': 0.4}),
            (self.company_bank, {'note': 'Ask for Mr Karim'} if 'note' in self.company_bank._fields else {'sequence': 7}),
            (self.customer, {'comment': 'Pays on time'}),
            (self.env['sale.export.lc']._open_for(order), {'lc_number': 'BTB-1', 'expiry_date': '2027-03-31'}),
        ]:
            record.write(vals)
            order.action_generate_pi()
            self.assertEqual(order._latest_pi_version(), latest, "%s: %s" % (record, list(vals)))

    def test_pi_old_versions_kept(self):
        """The versions issued stay as they were: values and PDF, whatever changes later"""
        order = self._order()
        order.action_generate_pi()
        first = order.pi_version_ids
        report = self.env.ref('bd_proforma_invoice.action_report_pi_version')
        stored = ['pi_number', 'version', 'pi_date', 'currency_id', 'amount_total', 'note', 'content_hash', 'attachment_id',
                  'create_uid', 'create_date']
        values, content = first.read(stored), first.attachment_id.raw.content
        self.assertIn(b'BRAKBDDH', content)
        self.company.name = 'Standard Cartons PLC'
        self.company_bank.bank_bic = 'NEWSWIFT'
        self.carton.hs_code = '4819.10.00'
        order.order_line.product_uom_qty = 5
        self.assertEqual(report.retrieve_attachment(first).raw.content, content)
        order.action_generate_pi()
        second = order._latest_pi_version()
        self.assertEqual(second.version, 2)
        for text in (b'Standard Cartons PLC', b'NEWSWIFT', b'4819.10.00'):
            self.assertIn(text, second.attachment_id.raw.content)
            self.assertNotIn(text, first.attachment_id.raw.content)
        first.invalidate_recordset()
        self.assertEqual(first.read(stored), values)
        self.assertEqual(first.attachment_id.raw.content, content)
        self.assertEqual(report.retrieve_attachment(first), first.attachment_id, "downloaded as issued")
        wizard = self.env['sale.pi.send.wizard'].with_context(order.action_send_pi()['context']).create({})
        wizard.version_id = first
        composer = self.env['mail.compose.message'].browse(wizard.action_continue()['res_id'])
        self.assertEqual(composer.attachment_ids.raw.content, content, "emailed as issued")
