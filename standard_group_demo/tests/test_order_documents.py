import base64
from datetime import date

from odoo.fields import Command
from odoo.tests import TransactionCase, tagged

PDF = b'%PDF-1.4 supplier file'


@tagged('post_install', '-at_install')
class TestSupplierFilesInOrderDocuments(TransactionCase):
    """The supplier's files of a PO (its PI, the LC's shipping documents) in the PO's Documents"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.po_approval_enabled = False
        cls.vendor = cls.env['res.partner'].create({'name': 'Docs Mill', 'email': 'docsmill@example.com',
                                                    'supplier_rank': 1, 'is_company': True})
        product = cls.env['product.product'].create({'name': 'Docs Liner', 'type': 'consu',
                                                     'supplier_taxes_id': [Command.clear()]})
        cls.order = cls.env['purchase.order'].create({
            'partner_id': cls.vendor.id, 'lc_type': 'sight',
            'order_line': [Command.create({'product_id': product.id, 'product_qty': 10, 'price_unit': 100})],
        })
        cls.order.button_confirm()

    def _files(self):
        folder = self.order.order_documents_folder_id
        return self.env['documents.document'].search([('folder_id', '=', folder.id), ('type', '!=', 'folder')]) \
            if folder else self.env['documents.document']

    def test_pi_and_lc_documents_filed(self):
        pi = self.env['purchase.supplier.pi'].sudo()._submit(
            self.order, {'pi_number': 'PI-DOC', 'pi_date': date.today(), 'amount': self.order.amount_total,
                         'currency_id': self.order.currency_id.id}, [('pi.pdf', PDF)], self.vendor)
        self.assertIn('pi.pdf', self._files().mapped('name'), "the supplier's PI in the PO's Documents")
        pi.action_accept()
        lc = self.env['purchase.import.lc'].create({'order_id': self.order.id})
        lc.write({'state': 'opened'})
        doc_type = self.env.ref('standardmh_import_lc.lc_document_type_commercial_invoice')
        lc._portal_upload_document(doc_type, 'ci.pdf', PDF, '', self.vendor)
        self.assertIn('ci.pdf', self._files().mapped('name'), "the LC's shipping document too")
        self.order.invalidate_recordset(['order_document_count'])
        self.assertGreaterEqual(self.order.order_document_count, 2)
        # the documents linked from the PO (its PI) are not filed twice
        self.assertEqual(self._files().mapped('name').count('pi.pdf'), 1)
