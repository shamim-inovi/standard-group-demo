{
    'name': "Import / Export Dashboard",
    'summary': "Dashboards app: pipeline, export and import LCs, bond licence, suppliers, claims",
    'description': """
One dashboard for management in Odoo's Dashboards app (Dashboards > Import / Export > LC & Trade Overview):
the sales pipeline by stage, the open export (back-to-back) and import LCs with their maturities
in the next 30 days, the bond licence balances with the low-balance items, the suppliers'
on-time delivery and accepted price against the Comparative Statement's lowest offer (L1), and the
open supplier claims. Filters on top (period, customer / vendor, salesperson / buyer, product, bond
licence) apply to every card and table; a card opens the records it counts.
    """,
    'author': "Shamim Hossen",
    'category': 'Productivity/Dashboard',
    'version': '20.0.1.2.0',
    'license': 'LGPL-3',
    'depends': [
        'spreadsheet_dashboard',
        'crm',
        'purchase_stock',  # vendor.delay.report: on-time delivery per vendor
        'bd_proforma_invoice',  # export (back-to-back) LC, export status, maturity
        'standardmh_import_lc',  # import LC, maturity
        'standardmh_bond_license',  # licence balances
        'VendorBid',  # Comparative Statement, landed cost, L1
        'standardmh_purchase_claim',  # open supplier claims
    ],
    'data': [
        'data/dashboard.xml',
    ],
    'assets': {
        # the search bar of every dashboard: facets after a filter picked in the search bar
        'spreadsheet.o_spreadsheet': [
            'standardmh_management_dashboard/static/src/dashboard_search_bar_patch.js',
        ],
    },
}
