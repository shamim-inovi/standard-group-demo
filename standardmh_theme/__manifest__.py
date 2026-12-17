{
    'name': 'StandardMH Theme',
    'version': '20.0.1.0.0',
    'summary': "StandardMH Group's colours for the Odoo backend (internal users) and the website / portal (vendors, customers)",
    'description': """
The brand colours of the StandardMH Group logo, red #D02D1A and black #131313:

* Backend: Odoo's brand and action colours (buttons, links, active states), light and dark mode,
  and a red line under the main menu.
* Website and portal: the website's colours set to StandardMH's on install (Website > Theme >
  Colors, editable there); portal pages (/my/...) get cards, table headers and a tinted page
  in those colours.
""",
    'category': 'Theme',
    'author': 'Inovi Solutions',
    'depends': ['web', 'website'],
    'post_init_hook': 'post_init_hook',
    'assets': {
        # backend (and every bundle using Odoo's variables): defined first, so they win over the
        # defaults of web and web_enterprise (all `!default`)
        'web._assets_primary_variables': [
            ('prepend', 'standardmh_theme/static/src/scss/primary_variables.scss'),
        ],
        'web.dark_mode_variables': [
            ('before', 'standardmh_theme/static/src/scss/primary_variables.scss',
             'standardmh_theme/static/src/scss/primary_variables.dark.scss'),
        ],
        'web.assets_backend': [
            'standardmh_theme/static/src/scss/backend.scss',
        ],
        'web.assets_frontend': [
            'standardmh_theme/static/src/scss/portal.scss',
        ],
    },
    'license': 'LGPL-3',
    'installable': True,
}
