import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """The local suppliers become Square and Bashundhara (20.0.2.42.0): the reordering rules of
    starch, ink and wire (noupdate) move from Teesta's vendor prices to Square's, before the
    module update removes Teesta's. Teesta and the old mills stay where an order uses them."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    for key in ('starch', 'ink_black', 'stitching_wire'):
        old = env.ref('standard_group_demo.pkg_supplierinfo_teesta_%s' % key, raise_if_not_found=False)
        new = env.ref('standard_group_demo.pkg_supplierinfo_square_%s' % key, raise_if_not_found=False)
        if not (old and new):
            continue
        rules = env['stock.warehouse.orderpoint'].with_context(active_test=False).search(
            [('supplier_id', '=', old.id)])
        rules.supplier_id = new
        _logger.info("%s: %s reordering rule(s) moved to Square", key, len(rules))
