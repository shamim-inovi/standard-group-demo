from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """NEW-05: the vendors quote their claim tolerance on the portal (the demo shows it). Once:
    switching it off later stays off."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    company = env.ref('base.main_company', raise_if_not_found=False)
    if company:
        company.claim_tolerance_quoted = True
