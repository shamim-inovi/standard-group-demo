from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Import Shortage and Claims: the account of the goods missing on an import and of the credit
    note for them. Once, and only where none is set; nothing already booked is changed"""
    env = api.Environment(cr, SUPERUSER_ID, {})
    company = env.ref('base.main_company', raise_if_not_found=False)
    if company:
        company._sg_setup_shortage_account()
