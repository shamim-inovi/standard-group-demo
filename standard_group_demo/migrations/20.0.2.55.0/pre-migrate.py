import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)

# vendors removed from the data in 20.0.2.42.0 (the local suppliers became Square and Bashundhara)
REMOVED_VENDORS = ('pkg_vendor_teesta', 'pkg_vendor_rupsha', 'pkg_vendor_shitalakshya')


def migrate(cr, version):
    """A removed vendor still used (a bill, an order...) cannot be deleted by the module update
    ("The partner cannot be deleted because it is used in Accounting"), which then fails: delete
    the unused ones here, keep the others (noupdate, so the update leaves them)."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    for name in REMOVED_VENDORS:
        data = env['ir.model.data'].search(
            [('module', '=', 'standard_group_demo'), ('name', '=', name), ('model', '=', 'res.partner')])
        partner = env['res.partner'].browse(data.res_id).exists()
        if not partner:
            continue
        try:
            with cr.savepoint():
                partner.unlink()
            _logger.info("%s: deleted", name)
        except Exception as error:  # noqa: BLE001  used: kept
            data.noupdate = True
            _logger.info("%s: kept, still used (%s)", name, error)
