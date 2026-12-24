from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """The LC margins paid without a partner: on the supplier, like the rest of the LC"""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['purchase.import.lc'].search([])._set_margin_supplier()
