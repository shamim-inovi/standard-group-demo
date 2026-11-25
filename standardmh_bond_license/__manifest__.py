{
    'name': 'Bond License',
    'version': '20.0.1.1.0',
    'summary': 'Customs bond licenses: permitted raw material quantities, deducted on receipt',
    'description': """
Bond licenses of a deemed exporter (Bangladesh): each license permits a quantity of some raw
materials for a period. Every quantity received into stock against a purchase order is deducted
(vendor returns give it back), and confirming a purchase order checks the remaining balance.
""",
    'category': 'Supply Chain/Inventory',
    'author': 'Inovi',
    'license': 'LGPL-3',
    'depends': ['purchase_stock', 'mail'],
    'data': [
        'security/bond_security.xml',
        'security/ir.access.csv',
        'data/ir_cron_data.xml',
        'wizard/bond_limit_warning_views.xml',
        'wizard/bond_adjustment_views.xml',
        'wizard/bond_statement_views.xml',
        'views/bond_license_views.xml',
        'views/bond_deduction_views.xml',
        'views/purchase_views.xml',
        'views/stock_views.xml',
        'views/res_config_settings_views.xml',
        'report/bond_statement_report.xml',
        'views/bond_menus.xml',
    ],
    'demo': [
        'demo/bond_license_demo.xml',
    ],
    'installable': True,
    'application': False,
}
