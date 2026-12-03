from odoo import api, SUPERUSER_ID
from odoo.tools import float_compare


def migrate(cr, version):
    """The PI versions issued before the PI was fingerprinted: the latest one takes the order's
    fingerprint when the order looks unchanged since (same total, no line written after it), so
    that Generate PI prints it again instead of issuing a version with nothing new. The documents
    uploaded before: a copy in the chatter (and so in Documents)."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    for order in env['sale.order'].search([('pi_version_ids', '!=', False)]):
        latest = order._latest_pi_version()
        if latest.content_hash:
            continue
        lines_written = max(order.order_line.mapped('write_date') or [latest.create_date])
        if lines_written <= latest.create_date and not float_compare(
                latest.amount_total, order.amount_total, precision_rounding=order.currency_id.rounding):
            latest.content_hash = order._pi_fingerprint()
    labels = env['sale.order']._deemed_file_labels()
    domain = ['|'] * (len(labels) - 1) + [(field, '!=', False) for field in labels]
    for order in env['sale.order'].search(domain):
        order._deemed_file_copies(labels)
    for move in env['account.move'].search([('mushok_file', '!=', False)]):
        move._deemed_file_copies({'mushok_file': env._("Mushok 6.3")})
