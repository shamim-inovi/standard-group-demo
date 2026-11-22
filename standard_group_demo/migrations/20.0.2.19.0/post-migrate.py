import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """No more opening stock of paper reels (20.0.2.19.0): the 13 reels loaded by the data, with no
    purchase behind them, are counted to 0 (an inventory adjustment). Their lots stay, with their
    history. The data was noupdate: its xml ids are removed here too."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    data = env['ir.model.data'].search([
        ('module', '=', 'standard_group_demo'),
        '|', ('name', '=like', 'pkg_lot_reel_%'), ('name', '=like', 'pkg_quant_reel_%'),
    ])
    lots = env['stock.lot'].browse(data.filtered(lambda d: d.model == 'stock.lot').mapped('res_id')).exists()
    quants = env['stock.quant'].search([
        ('lot_id', 'in', lots.ids), ('location_id.usage', '=', 'internal'), ('quantity', '>', 0),
    ])
    for quant in quants.with_context(inventory_name="Opening stock removed"):
        try:
            with cr.savepoint():
                quant.inventory_quantity = 0
                quant._apply_inventory()
                quant.inventory_quantity_set = False
        except Exception:
            _logger.warning("Opening reel %s not counted to 0, do it by hand", quant.lot_id.name, exc_info=True)
    data.unlink()
