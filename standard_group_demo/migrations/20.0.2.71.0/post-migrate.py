from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """The procurement demo mode (VendorBid 20.0.1.53.0) on for the demo's companies (a new
    install gets it from pkg_procurement_demo_data.xml)"""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['res.company'].search([]).write({'vb_demo_mode': True})
