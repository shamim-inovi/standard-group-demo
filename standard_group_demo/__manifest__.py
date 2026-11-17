{
    'name': "Standard Group Demo",
    'summary': "Demo configuration and data for the Standard Group business case",
    'description': """
Loads the Standard Group business case on top of the standard apps.
Everything is loaded as regular data (not demo data), so it also loads on an
Odoo.sh production build.
    """,
    'author': "Shamim Hossen",
    'category': 'Hidden',
    'version': '20.0.1.0.0',
    'license': 'LGPL-3',
    'depends': [
        # add the apps the business case needs (e.g. 'sale_management', 'stock', 'project')
        'contacts',
    ],
    'data': [
        'data/res_partner_data.xml',
    ],
    'post_init_hook': 'post_init_hook',
}
