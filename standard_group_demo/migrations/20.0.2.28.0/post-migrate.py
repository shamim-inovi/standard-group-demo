import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)

# kg, rounded to whole tons when ordered: the lighter GSM used more
LEVELS = {'liner_150': (2000, 7000), 'liner_200': (1000, 5000),
          'fluting_100': (2000, 7000), 'fluting_120': (1000, 5000)}


def migrate(cr, version):
    """Lower paper reel reordering levels (20.0.2.28.0): the importers sell from 1 t (the rules
    are noupdate)."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    data = env['ir.model.data'].search([
        ('module', '=', 'standard_group_demo'), ('model', '=', 'stock.warehouse.orderpoint'),
        ('name', '=like', 'pkg_orderpoint_reel_%'),
    ])
    for imd in data:
        kind = imd.name[len('pkg_orderpoint_reel_'):].rsplit('_', 1)[0]
        orderpoint = env['stock.warehouse.orderpoint'].browse(imd.res_id).exists()
        if orderpoint and kind in LEVELS:
            low, high = LEVELS[kind]
            orderpoint.write({'product_min_qty': low, 'product_max_qty': high})
            _logger.info("Reordering rule %s: %s-%s kg", imd.name, low, high)
