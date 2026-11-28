from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    """File the attachments of the middle steps of multi-step routes (quality control, store,
    pick, pack), now found through their move chain"""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['ir.attachment']._order_documents_file_existing()
