from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """The supplier's files uploaded before 20.0.2.77.0 (Proforma Invoices, LC documents, claims)
    filed in their purchase order's Documents folder"""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['purchase.import.lc.document'].search([])._sg_file_in_order_folder()
    env['ir.attachment']._order_documents_file_existing()
