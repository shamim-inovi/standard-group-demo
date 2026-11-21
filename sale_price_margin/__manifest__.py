{
    'name': "Sales Price from Cost",
    'summary': "Action on products: set the sales price to the cost plus a margin %",
    'description': """
Select products or product variants, Action > Update Sales Price, give a margin (1 to 100 %):
the sales price becomes cost x (1 + margin). A product with one variant gets it as its Sales
Price; a variant of a product with several variants (whose Sales Price is shared) gets it as a
fixed price on the chosen pricelist.
    """,
    'author': "Shamim Hossen",
    'category': 'Sales/Sales',
    'version': '20.0.1.0.0',
    'license': 'LGPL-3',
    'depends': ['sale'],
    'data': [
        'security/ir.access.csv',
        'wizard/product_price_margin_views.xml',
    ],
}
