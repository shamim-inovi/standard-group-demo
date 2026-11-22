import logging

from odoo import SUPERUSER_ID, api
from odoo.addons.standard_group_demo.hooks import ensure_usd_rate

_logger = logging.getLogger(__name__)

# kg: the lighter GSM used more; max - min is at least Huaxin's minimum order (20 t)
LEVELS = {'liner_150': (10000, 30000), 'liner_200': (5000, 25000),
          'fluting_100': (10000, 30000), 'fluting_120': (5000, 25000)}


def migrate(cr, version):
    """Paper reels imported only (20.0.2.26.0): the local mills' vendor prices go (the update
    deletes them), the reels' reordering rules buy from Huaxin (China) by the ton; a USD rate
    when the company has none."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    ton = env.ref('uom.product_uom_ton')
    data = env['ir.model.data'].search([
        ('module', '=', 'standard_group_demo'), ('model', '=', 'stock.warehouse.orderpoint'),
        ('name', '=like', 'pkg_orderpoint_reel_%'),
    ])
    for imd in data:
        key = imd.name[len('pkg_orderpoint_reel_'):]  # liner_150_42
        kind, deckle = key.rsplit('_', 1)
        orderpoint = env['stock.warehouse.orderpoint'].browse(imd.res_id).exists()
        seller = env.ref('standard_group_demo.pkg_supplierinfo_cn_huaxin_' + key, raise_if_not_found=False)
        if not orderpoint or not seller or kind not in LEVELS:
            continue
        low, high = LEVELS[kind]
        orderpoint.write({
            'supplier_id': seller.id,
            'replenishment_uom_id': ton.id,
            'product_min_qty': low,
            'product_max_qty': high,
        })
        _logger.info("Reordering rule %s: Huaxin, by the ton, %s-%s kg", key, low, high)
    ensure_usd_rate(env, env.ref('base.main_company'))
