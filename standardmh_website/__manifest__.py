{
    'name': "StandardMH Website",
    'summary': "The supplier portal's footer, header contact and logo: StandardMH Group, not Odoo's sample",
    'description': """
Review of 4 Dec 2026, PRC-02: the website (supplier portal) without Odoo's sample content.
The footer gives the portal links, a short company text and the company's address, email and
phone; the header's phone and email are the company's. Both read the company, nothing hardcoded.
The websites show the company's logo, and follow it when it changes.
    """,
    'author': "Shamim Hossen",
    'category': 'Website',
    'version': '20.0.1.1.0',
    'license': 'LGPL-3',
    'depends': ['website', 'VendorBid'],
    'data': [
        'views/website_templates.xml',
    ],
}
