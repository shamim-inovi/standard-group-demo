from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    """The one customer's offer kept on an estimation until now: its first recorded offer. Who
    recorded it: the author of the lead's note about it, else nobody."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    estimations = env['carton.estimation'].search([
        ('customer_offer_price', '!=', 0), ('customer_offer_ids', '=', False)])
    for estimation in estimations:
        note = env['mail.message'].search([
            ('model', '=', 'crm.lead'), ('res_id', '=', estimation.lead_id.id),
            ('body', 'like', '%s: ' % estimation.name), ('create_date', '>=', estimation.create_date),
            ('message_type', '=', 'notification'),
        ], order='id desc', limit=1) if estimation.lead_id else env['mail.message']
        env['carton.estimation.offer'].create({
            'estimation_id': estimation.id,
            'currency_id': estimation.offer_currency_id.id,
            'price': estimation.customer_offer_price,
            'date': estimation.customer_offer_date or estimation.write_date.date(),
            'note': estimation.customer_offer_note,
            'user_id': note.create_uid.id,
        })
