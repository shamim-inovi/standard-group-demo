{
    'name': "Sales Price from Cost",
    'summary': "Action on products: set the sales price for a margin % on the cost",
    'description': """
Select products or product variants, Action > Update Sales Price, give a margin (1 to 99 %):
the Sales Price of each product and variant becomes cost / (1 - margin), 0 without a cost.
    """,
    'author': "Shamim Hossen",
    'category': 'Sales/Sales',
    'version': '20.0.1.3.0',
    'license': 'LGPL-3',
    'depends': ['sale'],
    'data': [
        'security/ir.access.csv',
        'wizard/product_price_margin_views.xml',
    ],
}
