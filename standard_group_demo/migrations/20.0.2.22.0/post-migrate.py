import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Standard carton back to liner 150 / fluting 100 GSM (20.0.2.22.0): the data reloads its BoM,
    its price on the Standard Group Price List becomes 31 (tools/gen_cartons.py)."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    item = env.ref('standard_group_demo.pkg_pricelist_item_carton_3p_s_std', raise_if_not_found=False)
    if item:
        _logger.info("Standard carton price: %s -> 31", item.fixed_price)
        item.fixed_price = 31
