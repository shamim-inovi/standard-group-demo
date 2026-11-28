from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.fields import Command
from odoo.tests import tagged


@tagged('post_install', '-at_install')
class TestOrderDocumentFolder(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids = [Command.link(cls.env.ref(xmlid).id) for xmlid in (
            'sales_team.group_sale_manager', 'purchase.group_purchase_manager', 'stock.group_stock_manager',
            'documents.group_documents_user')]
        cls.product = cls.env['product.product'].create({
            'name': 'Kraft Reel', 'is_storable': True, 'standard_price': 10, 'list_price': 20,
            'purchase_method': 'receive', 'invoice_policy': 'delivery',
        })
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        # one step by default, whatever another module set (standard_group_demo: 3 steps)
        cls.warehouse.write({'reception_steps': 'one_step', 'delivery_steps': 'ship_only'})
        cls.Document = cls.env['documents.document']

    def _attach(self, record, name):
        return self.env['ir.attachment'].create({
            'name': name, 'res_model': record._name, 'res_id': record.id,
            'raw': b'file %s' % name.encode(),
        })

    def _folder_files(self, order):
        return self.Document.search([('folder_id', '=', order.order_documents_folder_id.id)]).mapped('name')

    def _done(self, picking):
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
        picking.move_ids.picked = True
        picking.button_validate()
        self.assertEqual(picking.state, 'done')

    def test_purchase_flow(self):
        po = self.env['purchase.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [(0, 0, {'product_id': self.product.id, 'product_qty': 5, 'price_unit': 10})],
        })
        self.assertFalse(po.order_documents_folder_id, "no folder before the first file")
        self._attach(po, 'quotation.txt')
        folder = po.order_documents_folder_id
        self.assertTrue(folder)
        self.assertEqual(folder.name, po.name)
        self.assertEqual(folder.folder_id, self.env.ref('order_document_folder.folder_purchase_orders'))
        self.assertEqual((folder.res_model, folder.res_id), ('purchase.order', po.id))

        po.button_confirm()
        receipt = po.picking_ids
        self._attach(receipt, 'packing_list.txt')
        self._done(receipt)

        po.action_create_invoice()
        bill = po.invoice_ids
        bill.invoice_date = bill.date
        bill_file = self._attach(bill, 'vendor_bill.txt')
        # documents_account files the main attachment in its journal's folder: it stays in the order's
        bill.message_main_attachment_id = bill_file
        bill.action_post()
        payment = self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=bill.ids).create({})._create_payments()
        self._attach(payment, 'bank_advice.txt')

        self.assertCountEqual(self._folder_files(po),
                              ['quotation.txt', 'packing_list.txt', 'vendor_bill.txt', 'bank_advice.txt'])
        self.assertEqual(po.order_document_count, 4)
        self.assertEqual(self.Document.search([('attachment_id', '=', bill_file.id)]).res_model, 'account.move',
                         "the document stays linked to the bill")
        action = po.action_open_order_documents()
        self.assertEqual(action['context']['searchpanel_default_user_folder_id'], str(folder.id))

    def test_sale_flow(self):
        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [(0, 0, {'product_id': self.product.id, 'product_uom_qty': 2})],
        })
        self.env['stock.quant']._update_available_quantity(self.product, self.warehouse.lot_stock_id, 2)
        so.action_confirm()
        delivery = so.picking_ids
        self._attach(delivery, 'delivery_challan.txt')
        self._done(delivery)
        invoice = so._create_invoices()
        self._attach(invoice, 'signed_invoice.txt')

        folder = so.order_documents_folder_id
        self.assertEqual(folder.name, so.name)
        self.assertEqual(folder.folder_id, self.env.ref('order_document_folder.folder_sale_orders'))
        self.assertCountEqual(self._folder_files(so), ['delivery_challan.txt', 'signed_invoice.txt'])

    def test_not_filed(self):
        """Files of records with no order stay out of the order folders"""
        internal = self.env['stock.picking'].create({
            'picking_type_id': self.warehouse.int_type_id.id,
            'location_id': self.warehouse.lot_stock_id.id,
            'location_dest_id': self.warehouse.lot_stock_id.id,
        })
        files = self._attach(internal, 'internal.txt') | self._attach(self.partner_a, 'partner.txt')
        documents = self.Document.search([('attachment_id', 'in', files.ids)])
        roots = self.env.ref('order_document_folder.folder_sale_orders') \
            | self.env.ref('order_document_folder.folder_purchase_orders')
        self.assertFalse(documents.folder_id & (roots | roots.children_ids))

    def test_existing_attachments(self):
        """The install files the attachments made before it"""
        po = self.env['purchase.order'].create({'partner_id': self.partner_a.id})
        self.env['ir.attachment'].with_context(no_document=True).create({
            'name': 'old.txt', 'res_model': 'purchase.order', 'res_id': po.id, 'raw': b'old'})
        self.assertFalse(po.order_documents_folder_id)
        self.env['ir.attachment']._order_documents_file_existing()
        self.assertEqual(self._folder_files(po), ['old.txt'])

    def test_three_steps(self):
        """The middle steps of a 3-step receipt and delivery go to the order's folder too"""
        self.warehouse.write({'reception_steps': 'three_steps', 'delivery_steps': 'pick_pack_ship'})
        po = self.env['purchase.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [(0, 0, {'product_id': self.product.id, 'product_qty': 5, 'price_unit': 10})],
        })
        po.button_confirm()
        receipt = po.picking_ids
        self.assertEqual(len(receipt), 1)
        self._done(receipt)
        quality = receipt.move_ids.move_dest_ids.picking_id
        self.assertEqual(quality.picking_type_id, self.warehouse.qc_type_id)
        self.assertFalse(quality.purchase_id, "the quality control step has no purchase line")
        self._attach(quality, 'qc_report.txt')
        self._done(quality)
        store = quality.move_ids.move_dest_ids.picking_id
        self.assertEqual(store.picking_type_id, self.warehouse.store_type_id)
        self._attach(store, 'putaway.txt')
        self.assertCountEqual(self._folder_files(po), ['qc_report.txt', 'putaway.txt'])

        so = self.env['sale.order'].create({
            'partner_id': self.partner_a.id,
            'order_line': [(0, 0, {'product_id': self.product.id, 'product_uom_qty': 2})],
        })
        so.action_confirm()
        # each step comes once the one before is done: pick, pack, then the delivery
        names = []
        for picking_type in (self.warehouse.pick_type_id, self.warehouse.pack_type_id, self.warehouse.out_type_id):
            picking = so.picking_ids.filtered(lambda p: p.state != 'done')
            self.assertEqual(picking.picking_type_id, picking_type)
            names.append('%s.txt' % picking_type.sequence_code)
            self._attach(picking, names[-1])
            self._done(picking)
        self.assertCountEqual(self._folder_files(so), names)
        self.assertFalse(set(self._folder_files(so)) & set(self._folder_files(po)))
