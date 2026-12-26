{
    'name': "Bangladesh Proforma Invoice (LC)",
    'summary': "Bangladesh-standard Proforma Invoice from a Sales Order, for local back-to-back LC",
    'description': """
Proforma Invoice (PI) for a Bangladeshi deemed exporter selling to garment factories against
local back-to-back LC: PI number and date on the Sales Order, LC terms on the payment term,
BIN / TIN / Bond License / ERC / IRC on the company and the customers, bank branch and
routing number, the HS code on the sales lines, and the "Proforma Invoice (BD)" report.

Deemed export flow: a Sale Type on the order, and one Export LC record per back-to-back LC, for one
order or the orders of a Master PI. Upload Document activities ask for the customer PO of each
order, for the LC, the UD and the UP of the LC, and for the Mushok 6.3 of each invoice (uploaded, or
generated and printed here); then one click on the LC emails the buyer one PDF of all the documents,
and the LC waits for the buyer's acceptance (or an amendment), its maturity date from the tenor,
until it is paid.
    """,
    'author': "Shamim Hossen",
    'category': 'Sales/Sales',
    'version': '20.0.1.18.0',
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
        'views/account_move_views.xml',
        'views/stock_picking_views.xml',
        'views/res_users_views.xml',
        'report/proforma_invoice_report.xml',
        'report/mushok_63_report.xml',
        'report/delivery_documents_report.xml',
        'wizard/btb_lc_wizard_views.xml',
        'wizard/export_stage_wizard_views.xml',
        'views/master_pi_views.xml',
        'views/export_lc_views.xml',
        'views/pi_version_views.xml',
    ],
    'assets': {
        # Bangla labels of the Mushok 6.3 (Noto Sans Bengali, shipped in static/src/fonts)
        'web.report_assets_common': [
            'bd_proforma_invoice/static/src/scss/report_bangla.scss',
        ],
    },
}
