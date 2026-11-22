from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """The 60" paper reels are gone (20.0.2.18.0): the data no longer has the reel width, its
    variants and their vendor prices, which the update removes. Their reordering rules are
    noupdate data, which the update keeps: remove them here, before the variants go."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    data = env['ir.model.data'].search([
        ('module', '=', 'standard_group_demo'),
        ('model', '=', 'stock.warehouse.orderpoint'),
        ('name', '=like', 'pkg_orderpoint_reel_%_60'),
    ])
    env['stock.warehouse.orderpoint'].browse(data.mapped('res_id')).exists().unlink()
