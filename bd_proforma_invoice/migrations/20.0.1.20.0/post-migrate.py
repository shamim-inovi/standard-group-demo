from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """One customer PO for the orders of a Master PI: their own Upload Customer PO activities
    replaced by one on the LC, and the status of these LCs counted again. No file is touched."""
    env = api.Environment(cr, SUPERUSER_ID, {'mail_activity_quick_update': True, 'tracking_disable': True})
    orders = env['sale.order'].search([('master_pi_id', '!=', False)])
    orders._deemed_sync_activities()
    lcs = orders.export_lc_id
    lcs._deemed_sync_activities()
    lcs._compute_export_status()
