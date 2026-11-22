import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Raw materials (20.0.2.20.0):
    - they are not sold: remove their pricelist rules, in any pricelist (e.g. made by an earlier
      Update Sales Price on the reels);
    - their cost comes from their purchases: those never received from a vendor, with no stock,
      get a cost of 0 (the reels had a starting cost in the data)."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    category = env.ref('standard_group_demo.pkg_categ_raw_materials', raise_if_not_found=False)
    if not category:
        return
    Item = env['product.pricelist.item'].with_context(active_test=False)
    items = Item.search([
        '|', '|',
        ('product_tmpl_id.categ_id', 'child_of', category.id),
        ('product_id.categ_id', 'child_of', category.id),
        ('categ_id', 'child_of', category.id),
    ])
    if items:
        _logger.info("Removing %s pricelist rules of raw materials", len(items))
        items.unlink()

    products = env['product.product'].with_context(active_test=False).search([
        ('categ_id', 'child_of', category.id), ('standard_price', '!=', 0),
    ])
    received = env['stock.move'].search([
        ('product_id', 'in', products.ids), ('state', '=', 'done'),
        ('location_id.usage', '=', 'supplier'),
    ]).product_id
    for product in products - received:
        if product.with_context(company_id=False).qty_available:
            continue
        product.standard_price = 0.0
        _logger.info("Cost 0 (never received): %s", product.display_name)
