from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Quotations whose vendor already wrote on them (questions asked before 20.0.1.44.0): flagged,
    so answers sent from the requisition reach them, and the vendor follows them (the emails)"""
    env = api.Environment(cr, SUPERUSER_ID, {})
    quotations = env['purchase.order'].search([('rfp_id', '!=', False), ('state', '!=', 'cancel')])
    for quotation in quotations:
        vendor = quotation.partner_id.commercial_partner_id
        if quotation.message_ids.filtered(
                lambda m: m.message_type == 'comment' and m.author_id.commercial_partner_id == vendor):
            quotation.vb_has_questions = True
        if quotation.partner_id not in quotation.message_partner_ids:
            quotation.message_subscribe(partner_ids=quotation.partner_id.ids)
