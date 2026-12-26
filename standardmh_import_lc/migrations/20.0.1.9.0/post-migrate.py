from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """The LCs whose order has no vendor quotation PDF get the order printed by Odoo on their
    Documents (an LC already submitted keeps what it went with, the missing quotation added)"""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['purchase.import.lc'].search([('state', '!=', 'cancelled')])._sync_linked_documents()
