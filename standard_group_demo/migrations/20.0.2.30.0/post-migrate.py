import logging

from odoo import SUPERUSER_ID, api

from odoo.addons.standard_group_demo.hooks import USD_RATE

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """The carton pricelist in USD (20.0.2.30.0), for deemed export: the Standard Group Price
    List (noupdate) becomes USD and its fixed prices, the Estimation's too, go from BDT to USD
    at USD_RATE. The Special Price List (5 % off it) is USD from its data. The orders keep their
    currency."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    pricelist = env.ref('standard_group_demo.pkg_pricelist', raise_if_not_found=False)
    usd = env.ref('base.USD')
    if not pricelist or pricelist.currency_id == usd:
        return
    for item in pricelist.item_ids.filtered(lambda i: i.compute_price == 'fixed'):
        price = round(item.fixed_price / USD_RATE, 2)
        _logger.info("%s: %s BDT -> %s USD", item.product_id.display_name or item.display_name,
                     item.fixed_price, price)
        item.fixed_price = price
    pricelist.currency_id = usd
