{
    'name': 'Import LC',
    'version': '20.0.1.4.0',
    'summary': 'PO approval steps, supplier Proforma Invoice on the portal, import LC up to payment',
    'description': """
After the purchase order of the Procurement app (VendorBid):

- PO approval (optional, Settings > Procurement): configured steps in order, like the CS approval.
- Supplier Proforma Invoice: uploaded by the supplier on the portal, accepted or sent back for an
  amendment, one version per upload.
- Import LC (ILC/YYYY/####), one per PO: approval steps, bank submission, opening (the supplier is
  emailed the LC copy and sees it on the portal), shipping documents uploaded by the supplier,
  documents received, acceptance (maturity, the vendor bills' due date, a reminder), payment.
""",
    'category': 'Purchases',
    'author': 'Inovi',
    'license': 'LGPL-3',
    'depends': ['VendorBid', 'purchase_stock', 'account', 'portal'],
    'data': [
        'security/ir.access.csv',
        'data/ir_sequence_data.xml',
        'data/mail_activity_type_data.xml',
        'data/lc_document_type_data.xml',
        'data/mail_template_data.xml',
        'wizard/wizard_views.xml',
        'views/approval_step_views.xml',
        'views/purchase_order_views.xml',
        'views/supplier_pi_views.xml',
        'views/import_lc_views.xml',
        'views/company_document_views.xml',
        'views/res_config_settings_views.xml',
        'views/portal_templates.xml',
        'report/lc_application_report.xml',
        'views/menus.xml',
    ],
    'installable': True,
}
