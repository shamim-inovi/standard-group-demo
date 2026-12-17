# -*- coding: utf-8 -*-
{
    'name': "Procurement",

    'summary': "Register vendors, Create & Manage Requisitions, Manage Quotation submitted by vendors",

    'description': """
        This module is designed to efficiently manage suppliers and Requests for Proposals (RFPs).
        It allows users to create and manage RFPs, invite suppliers to submit bids, and evaluate the responses.
        The system facilitates the selection of suppliers, negotiation, and finalizing contracts, streamlining the procurement process.
    """,

    'author': "BJIT Limited",

    # Categories can be used to filter modules in modules listing
    # Check https://github.com/odoo/odoo/blob/15.0/odoo/addons/base/data/ir_module_category_data.xml
    # for the full list
    'category': 'Purchases',
    'version': '20.0.1.58.0',
    # any module necessary for this one to work correctly
    'depends': ['purchase', 'purchase_alternative', 'website', 'contacts', 'mail', 'portal_fit_to_screen'],
    'live_test_url': 'https://vendorbid.app-odoo.bjitgroup.org/app/preview',
    'license': 'LGPL-3',
    'external_dependencies': {'python': ['pydantic', 'email_validator']},
    'images': ['static/description/banner.gif'],
    'website': "https://odoo.bjitgroup.com/",
    'application': True,


    # always loaded
    'data': [
        'security/supplies_security.xml',
        'security/ir.access.csv',
        'wizard/supplies_rfp_report_wizard_views.xml',
        'views/views.xml',
        'views/website_views.xml',
        'views/templates.xml',
        'views/email_templates.xml',
        'views/supplies_registration_views.xml',
        'views/supplies_rfp_views.xml',
        'views/supplies_requester_views.xml',
        'views/supplies_menus.xml',
        'views/supplies_cs_views.xml',
        'views/res_company_views.xml',
        'views/res_config_settings_views.xml',
        'wizard/supplies_accept_justification_wizard_views.xml',
        'views/res_users_views.xml',
        'views/mail_blacklist_inherit.xml',
        'views/ir_sequence.xml',
        'views/res_partner_views.xml',
        'views/res_partner_bank_views.xml',
        'views/purchase_order_views.xml',
        'views/vb_quotation_version_views.xml',
        'views/portal_templates.xml',
        'views/partner_edit_request_views.xml',
        'report/supplies_rfp_templates.xml',
        'report/comparative_statement_report.xml',
        'wizard/supplies_blacklist_wizard_view.xml',
        'wizard/supplies_reject_application_wizard_views.xml',
        'data/cron.xml',
        'data/mail_activity_type_data.xml',
        'data/portal_entry_data.xml',
        'data/product_charge_data.xml',
    ],
    # only loaded in demonstration mode
    'demo': [
        'demo/products.xml',
        'demo/demo_users.xml',
        'demo/suppliers.xml',
        'demo/res.partner.csv',
        'demo/res.partner.bank.csv',
        'demo/supplies.contact.csv',
        'demo/supplies.registration.csv',
        'demo/registration_extra.xml',
        'demo/supplies.rfp.csv',
        'demo/mail.blacklist.csv',
        'demo/supplies.rfp.product.line.csv',
        'demo/purchase.order.csv',
        'demo/purchase.order.line.csv',
        'demo/supplies_requester.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'VendorBid/static/lib/jquery/jquery-3.7.1.min.js',
            'VendorBid/static/src/js/registration.js',
            'VendorBid/static/src/js/registration_demo.js',
        ],
        'web.assets_backend': [
            'VendorBid/static/src/scss/requisition_form.scss',
            'VendorBid/static/src/components/**/*.js',
            'VendorBid/static/src/components/**/*.xml',
            'VendorBid/static/src/components/**/*.scss',
        ],
    },
}
