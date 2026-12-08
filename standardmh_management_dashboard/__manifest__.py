{
    'name': "StandardMH Management Dashboard",
    'summary': "Dashboards app: pipeline, export and import LCs, bond licence, suppliers, claims",
    'description': """
One dashboard for management in Odoo's Dashboards app (Dashboards > StandardMH > Management):
the sales pipeline by stage, the open export (back-to-back) and import LCs with their maturities
in the next 30 days, the bond licence balances with the low-balance items, the suppliers'
on-time delivery and accepted price against the Comparative Statement's lowest offer (L1), and the
open claims (0 until a claim model is installed).
    """,
    'author': "Shamim Hossen",
    'category': 'Productivity/Dashboard',
    'version': '20.0.1.0.0',
    'license': 'LGPL-3',
    'depends': [
        'spreadsheet_dashboard',
        'crm',
        'purchase_stock',  # vendor.delay.report: on-time delivery per vendor
        'bd_proforma_invoice',  # export (back-to-back) LC, export status, maturity
        'standardmh_import_lc',  # import LC, maturity
        'standardmh_bond_license',  # licence balances
        'VendorBid',  # Comparative Statement, landed cost, L1
    ],
    'data': [
        'data/dashboard.xml',
    ],
}
