from odoo import fields
from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestProformaInvoice(TransactionCase):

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
            'carton_length': 400,
            'carton_width': 300,
            'carton_height': 250,
            'carton_ply': '5',
            'carton_paper': 'Kraft liner 200 GSM, fluting 120 GSM',
            'carton_print_colors': 2,
            'list_price': 1.25,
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

    def test_carton_spec(self):
        self.assertEqual(self.carton.carton_length, 400, "given on the template's create, kept on its variant")
        self.assertEqual(self.carton.product_tmpl_id.carton_ply, '5')
        self.assertEqual(self.carton.carton_spec, 'Size 400 x 300 x 250 mm (L x W x H), 5 ply, '
                                                  'Paper: Kraft liner 200 GSM, fluting 120 GSM, 2 colour print')
        order = self._order()
        self.assertIn(self.carton.carton_spec, order.order_line.name)
        self.assertEqual(order.order_line.hs_code, '481910')

    def test_defaults_and_pi(self):
        order = self._order()
        self.assertEqual(order.lc_opening_bank_id, self.customer_bank)
        self.assertEqual(order.lc_advising_bank_id, self.company_bank)
        self.assertEqual(order.lc_document_ids, self.docs)
        self.assertEqual(order.country_of_origin_id, self.bd)
        self.assertEqual(order.currency_id, self.usd)

        action = order.action_generate_pi()
        self.assertEqual(action['type'], 'ir.actions.report')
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
                     'Tolerance: 5%', 'LC must mention']:
            self.assertIn(text, html)
        self.assertNotIn('(DRAFT)', html)

    def test_views(self):
        """The views load; the variant form has the carton fields once"""
        for model in ('sale.order', 'res.partner', 'res.company', 'res.partner.bank', 'account.payment.term',
                      'product.template', 'product.product'):
            self.env[model].get_views([(False, 'form')])
        arch = self.env['product.product'].get_views([(False, 'form')])['views']['form']['arch']
        self.assertEqual(arch.count('name="carton_length"'), 1)
        arch = self.env['product.template'].get_views([(False, 'form')])['views']['form']['arch']
        self.assertEqual(arch.count('name="carton_length"'), 1)
