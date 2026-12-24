from datetime import date

from odoo.fields import Command
from odoo.tests import HttpCase, tagged

PDF = b'%PDF-1.4 portal test'


@tagged('post_install', '-at_install')
class TestImportLcPortal(HttpCase):
    """The supplier's PO page: PI upload, the LC once opened, shipping documents; another
    supplier sees nothing"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        cls.vendor_a, cls.vendor_b = cls.env['res.partner'].create([
            {'name': 'Portal Mill A', 'email': 'a@example.com', 'is_company': True},
            {'name': 'Portal Mill B', 'email': 'b@example.com', 'is_company': True},
        ])
        cls.users = {}
        for key, vendor in (('a', cls.vendor_a), ('b', cls.vendor_b)):
            cls.users[key] = Users.create({
                'name': f'{vendor.name} user', 'login': f'mill_{key}', 'password': f'mill_{key}_pass',
                'email': vendor.email, 'group_ids': [Command.set(cls.env.ref('base.group_portal').ids)],
                'partner_id': cls.env['res.partner'].create({'name': f'{vendor.name} user', 'parent_id': vendor.id,
                                                             'email': vendor.email}).id,
            })
        product = cls.env['product.product'].create({'name': 'Kraft Liner', 'type': 'consu'})
        cls.order = cls.env['purchase.order'].create({
            'partner_id': cls.vendor_a.id,
            'order_line': [Command.create({'product_id': product.id, 'product_qty': 20, 'price_unit': 600})],
        })
        cls.order.button_confirm()

    def _post(self, url, data, files):
        data = dict(data, csrf_token=self.csrf_token())
        return self.url_open(url, data=data, files=files, allow_redirects=True)

    def test_portal_pi_and_lc(self):
        page = f'/my/purchase/{self.order.id}'
        self.authenticate('mill_a', 'mill_a_pass')
        html = self.url_open(page).text
        self.assertIn('Upload your Proforma Invoice', html)
        response = self._post(f'{page}/supplier_pi', {
            'pi_number': 'HY-PI-77', 'pi_date': str(date.today()), 'amount': '12000',
            'currency_id': str(self.order.currency_id.id), 'supplier_note': 'Shipment in January',
        }, {'pi_files': ('pi.pdf', PDF, 'application/pdf')})
        self.assertEqual(response.status_code, 200)
        self.assertIn('your Proforma Invoice was uploaded', response.text)
        pi = self.order.supplier_pi_ids
        self.assertEqual((pi.pi_number, pi.version, pi.state), ('HY-PI-77', 1, 'submitted'))
        self.assertEqual(pi.attachment_ids.raw.content, PDF)
        self.assertEqual(pi.uploaded_by_partner_id, self.users['a'].partner_id)
        # the PI file downloads for its supplier
        download = self.url_open(f'{page}/lc_file/pi/{pi.attachment_ids.id}')
        self.assertEqual(download.content, PDF)

        # amendment: the comment on the page, a new version allowed
        pi._request_amendment('Please show the HS code')
        html = self.url_open(page).text
        self.assertIn('Please show the HS code', html)
        self.assertIn('Upload a new version (v2)', html)

        # another supplier: not its page, not its files, no upload
        self.authenticate('mill_b', 'mill_b_pass')
        self.assertNotIn('HY-PI-77', self.url_open(page).text)
        self.assertNotEqual(self.url_open(f'{page}/lc_file/pi/{pi.attachment_ids.id}').content, PDF)
        self._post(f'{page}/supplier_pi', {'pi_number': 'B-1', 'pi_date': str(date.today()), 'amount': '1'},
                   {'pi_files': ('b.pdf', PDF, 'application/pdf')})
        self.assertEqual(len(self.order.supplier_pi_ids), 1)

        # v2, accepted, the LC opened: the supplier sees it and uploads a B/L
        self.authenticate('mill_a', 'mill_a_pass')
        self._post(f'{page}/supplier_pi', {'pi_number': 'HY-PI-77A', 'pi_date': str(date.today()), 'amount': '12000'},
                   {'pi_files': ('pi2.pdf', PDF, 'application/pdf')})
        v2 = self.order.supplier_pi_id
        self.assertEqual((v2.version, pi.state), (2, 'superseded'))
        v2.action_accept()
        lc = self.env['purchase.import.lc'].create({'order_id': self.order.id})
        self.assertNotIn('id="import_lc"', self.url_open(page).text)  # not before the opening
        lc.write({'state': 'opened', 'lc_number': 'DBBL-ILC-9', 'issue_date': date.today()})
        html = self.url_open(page).text
        self.assertIn('DBBL-ILC-9', html)
        bl = self.env.ref('standardmh_import_lc.lc_document_type_bill_of_lading')
        response = self._post(f'{page}/lc_document', {'type_id': str(bl.id), 'note': 'Original 3/3'},
                              {'document_file': ('bl.pdf', PDF, 'application/pdf')})
        self.assertIn('your document was uploaded', response.text)
        document = lc.document_ids.filtered('by_supplier')
        self.assertEqual((document.type_id, document.by_supplier, document.uploaded_by_id),
                         (bl, True, self.users['a'].partner_id))
        self.assertEqual(self.url_open(f'{page}/lc_file/lc/{document.id}').content, PDF)
        # the whole set in one file: offered, and it completes each document asked on the transfer
        shipping_set = self.env.ref('standardmh_import_lc.lc_document_type_shipping_set')
        self.assertIn('Shipping Documents (all in one file)', self.url_open(page).text)
        picking = self.order.picking_ids[:1]
        ship_type = self.env.ref('standard_group_demo.pkg_picking_type_import_ship', raise_if_not_found=False)
        if ship_type:
            picking.picking_type_id = ship_type
        picking.activity_ids.unlink()
        for summary in ('Bill of Lading (B/L)', 'Commercial Invoice', 'Packing List', 'Certificate of Origin', 'LC Copy'):
            picking.activity_schedule('mail.mail_activity_data_upload_document', summary=summary,
                                      user_id=self.env.uid)
        lc.actual_shipment_date = False
        response = self._post(f'{page}/lc_document', {'type_id': str(shipping_set.id)},
                              {'document_file': ('set.pdf', PDF, 'application/pdf')})
        self.assertIn('your document was uploaded', response.text)
        self.assertEqual(picking.activity_ids.mapped('summary'), ['LC Copy'])
        self.assertEqual(lc.actual_shipment_date, date.today())
        # the documents linked from the PO and the company are not the supplier's to download
        linked = lc.document_ids.filtered('source')
        self.assertTrue(linked)
        for other in linked:
            self.assertNotEqual(self.url_open(f'{page}/lc_file/lc/{other.id}').status_code, 200)
