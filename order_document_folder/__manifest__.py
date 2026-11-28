{
    'name': 'Order Document Folders',
    'version': '20.0.1.1.0',
    'summary': 'One Documents folder per sales or purchase order, with the files of its transfers, invoices and payments',
    'description': """
Every sales order and purchase order gets its own folder in the Documents app, named after the
order (Sales Orders / S00012, Purchase Orders / P00012). The files uploaded on the order, on its
inventory operations (receipts, deliveries, returns, and the middle steps of a multi-step
route: quality control, store, pick, pack), on its invoices or vendor bills, on their
payments and on the landed costs of its receipts are filed in that folder. The folder is made with
the first file, or from the order's Documents button.
""",
    'category': 'Productivity/Documents',
    'author': 'Inovi',
    'license': 'LGPL-3',
    'depends': ['documents_account', 'sale_stock', 'purchase_stock'],
    'data': [
        'data/documents_folder_data.xml',
        'views/sale_order_views.xml',
        'views/purchase_order_views.xml',
    ],
    'post_init_hook': '_file_existing_attachments',
    'installable': True,
    'application': False,
}
