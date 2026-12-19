from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """The LCs made before: their Documents linked to the PO's vendor quotation PDF and accepted PI
    (and the company's papers, once uploaded)"""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['purchase.import.lc'].search([('state', '!=', 'cancelled')])._sync_linked_documents()
