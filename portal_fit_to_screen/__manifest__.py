{
    'name': 'Portal: Fit to Screen',
    'version': '20.0.1.0.0',
    'summary': 'Normal width / Fit to screen toggle on every customer and vendor portal page',
    'description': """
A toggle in the portal's breadcrumb row switches every portal page (/my/...) between the
website's centred column and the whole window: the website's header, the page and the footer
all widen. One choice for every portal page, kept in the browser.
""",
    'category': 'Website',
    'author': 'Inovi Solutions',
    'depends': ['portal'],
    'data': [
        'views/portal_templates.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'portal_fit_to_screen/static/src/js/portal_fit.js',
        ],
    },
    'license': 'LGPL-3',
    'installable': True,
}
