{
    'name': "Carton Estimation",
    'summary': "Estimate a corrugated carton (size, ply, paper) on a quotation; create its variant and BoM",
    'description': """
The quotation's Estimation button: give the carton's size (L x W x H), ply, liner and fluting GSM,
quantity and margin, and see the blank, the reel width, the board, the weight, the materials, the
cost, the price and the amount, with the formula of the cartons' BoMs. Then insert it into the
products (the carton variant, with its BoM and price, created when new: only that variant) or into
the quotation.
    """,
    'author': "Shamim Hossen",
    'category': 'Sales/Sales',
    'version': '20.0.1.0.0',
    'license': 'LGPL-3',
    'depends': ['sale', 'mrp_account'],
    'data': [
        'security/ir.access.csv',
        'wizard/carton_estimation_views.xml',
        'views/sale_order_views.xml',
        'views/res_config_settings_views.xml',
    ],
}
