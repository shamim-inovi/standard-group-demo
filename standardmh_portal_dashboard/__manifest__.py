{
    'name': 'Portal Dashboard (suppliers and customers)',
    'version': '20.0.1.0.0',
    'summary': "One portal page with all of a supplier's or customer's numbers, by period",
    'description': """
/my/dashboard: what a supplier or a customer has with the company at a glance, for a period:
quotations and requisitions, purchase orders, bills, payments, proforma invoices, import LCs and
claims (supplier); quotations, sales orders, invoices and payments (customer); and a monthly
chart. Each card opens its list. A card on My Account leads to it.
""",
    'category': 'Website',
    'author': 'Inovi Solutions',
    'depends': ['website', 'portal', 'purchase', 'sale', 'account'],
    'data': [
        'views/dashboard_templates.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'standardmh_portal_dashboard/static/src/scss/dashboard.scss',
        ],
    },
    'license': 'LGPL-3',
    'installable': True,
}
