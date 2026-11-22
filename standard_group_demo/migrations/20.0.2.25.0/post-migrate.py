from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """The procurement managers handle their notifications in Odoo (20.0.2.25.0): the activity
    of a requisition to approve or a quotation to accept comes to their Odoo inbox, besides the
    email (pkg_user_data.xml is noupdate)."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    for xmlid in ('pkg_user_procurement_head', 'pkg_user_procurement_manager'):
        user = env.ref('standard_group_demo.' + xmlid, raise_if_not_found=False)
        if user:
            user.notification_type = 'inbox'
