import logging

from odoo import api, SUPERUSER_ID

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """The proposals sent at a carton's sales price with 20.0.1.20.0 have no cost: from its BoM"""
    env = api.Environment(cr, SUPERUSER_ID, {})
    for estimation in env['carton.estimation'].search([('sales_price', '>', 0), ('material_cost', '=', 0)]):
        try:
            with cr.savepoint():
                estimation._fill_existing_cost()
        except Exception:  # the update goes on: only this proposal's cost stays empty
            _logger.warning("Carton estimation %s: its cost could not be filled", estimation.name, exc_info=True)
