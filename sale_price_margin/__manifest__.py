{
    'name': "Sales Price from Cost",
    'summary': "Action on products: set the sales price for a margin % on the cost",
    'description': """
Select products or product variants, Action > Update Sales Price, give a margin (1 to 99 %):
the Sales Price of each product and variant becomes cost / (1 - margin), 0 without a cost.
Action > Update Pricelist: the same on a pricelist you choose, its prices updated or added.
    """,
    'author': "Shamim Hossen",
    'category': 'Sales/Sales',
    'version': '20.0.1.4.0',
    'license': 'LGPL-3',
    'depends': ['sale'],
    'data': [
        'security/ir.access.csv',
        'wizard/product_price_margin_views.xml',
        'wizard/product_pricelist_margin_views.xml',
    ],
}
