{
    'name': "Bangladesh Proforma Invoice (LC)",
    'summary': "Bangladesh-standard Proforma Invoice from a Sales Order, for local back-to-back LC",
    'description': """
Proforma Invoice (PI) for a Bangladeshi deemed exporter selling to garment factories against
local back-to-back LC: PI number and date on the Sales Order, LC terms on the payment term,
BIN / TIN / Bond License / ERC / IRC on the company and the customers, bank branch and
routing number, the HS code on the sales lines, and the "Proforma Invoice (BD)" report.
    """,
    'author': "Shamim Hossen",
    'category': 'Sales/Sales',
    'version': '20.0.1.7.0',
    'license': 'LGPL-3',
    'depends': [
        'sale',
        'mail',
        'stock_delivery',  # the product's HS code (hs_code)
    ],
    'data': [
        'security/ir.access.csv',
        'data/res_country_data.xml',
        'data/ir_sequence_data.xml',
        'data/lc_required_document_data.xml',
        'views/lc_required_document_views.xml',
        'views/res_company_views.xml',
        'views/res_partner_views.xml',
        'views/res_partner_bank_views.xml',
        'views/account_payment_term_views.xml',
        'views/sale_order_views.xml',
        'report/proforma_invoice_report.xml',
        'wizard/btb_lc_wizard_views.xml',
        'views/master_pi_views.xml',
        'views/pi_version_views.xml',
    ],
}
