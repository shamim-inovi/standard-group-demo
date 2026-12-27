{
    'name': "Carton Estimation",
    'summary': "Estimate a corrugated carton (size, ply, paper) on a quotation; create its variant and BoM",
    'description': """
The quotation's (and the lead's) Estimation button: give the carton's size (L x W x H), ply, liner and fluting GSM,
quantity and margin, and see the blank, the reel width, the board, the weight, the materials, the
cost, the price and the amount, with the formula of the cartons' BoMs. Then insert it into the
products (the carton variant, with its BoM and price, created when new: only that variant) or into
the quotation; from a lead, make the lead's quotation with it. A carton that exists already is not
estimated: its sales price, for the quotation or a proposal to the lead's customer.
    """,
    'author': "Shamim Hossen",
    'category': 'Sales/Sales',
    'version': '20.0.1.20.0',
    'license': 'LGPL-3',
    'depends': ['sale', 'mrp_account', 'sale_crm'],
    'data': [
        'security/ir.access.csv',
        'data/ir_sequence_data.xml',
        'wizard/carton_estimation_views.xml',
        'wizard/estimation_offer_views.xml',
        'views/sale_order_views.xml',
        'views/crm_lead_views.xml',
        'views/carton_estimation_views.xml',
        'views/carton_estimation_mail.xml',
        'views/res_config_settings_views.xml',
    ],
}
