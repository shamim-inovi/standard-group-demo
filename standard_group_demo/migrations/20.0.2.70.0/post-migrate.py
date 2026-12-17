from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """standardmh_theme (20.0.2.69.0) is removed: its code is gone from the repository. Where it
    was installed, the website colours it set on install (the user_color_palette.scss
    customisation) are reset to the website's default ones, and the module is marked
    uninstalled (it has no data of its own: only assets, which go with its code)"""
    cr.execute("SELECT state FROM ir_module_module WHERE name = 'standardmh_theme'")
    row = cr.fetchone()
    if not row or row[0] not in ('installed', 'to upgrade', 'to install'):
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    for website in env['website'].search([]):
        env['website.assets'].with_context(website_id=website.id).reset_asset(
            '/website/static/src/scss/options/colors/user_color_palette.scss', 'web.assets_frontend')
    cr.execute("UPDATE ir_module_module SET state = 'uninstalled', latest_version = NULL WHERE name = 'standardmh_theme'")
    cr.execute("DELETE FROM ir_module_module_dependency WHERE name = 'standardmh_theme'")
