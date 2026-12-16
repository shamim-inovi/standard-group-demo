from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """The vendors' questions copied on the requisitions before 20.0.1.45.0 were notes: made
    messages, so they show in a bubble like the procurement team's (nothing is sent again)"""
    env = api.Environment(cr, SUPERUSER_ID, {})
    comment = env.ref('mail.mt_comment')
    note = env.ref('mail.mt_note')
    copies = env['mail.message'].search([
        ('model', '=', 'supplies.rfp'), ('subtype_id', '=', note.id), ('body', 'ilike', 'Question from'),
        ('body', 'ilike', '/odoo/purchase/'),
    ])
    copies.write({'message_type': 'comment', 'subtype_id': comment.id})
