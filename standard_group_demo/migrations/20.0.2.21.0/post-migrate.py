import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """20.0.2.21.0:
    - cost 0 for the raw materials and finished goods with no stock: those not produced or
      bought yet, or used up. The next receipt or manufacturing order sets the cost;
    - two carton variants only (_carton_variants)."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    categories = env['product.category']
    for xmlid in ('pkg_categ_raw_materials', 'pkg_categ_finished_goods'):
        categories |= env.ref('standard_group_demo.' + xmlid, raise_if_not_found=False) or categories
    for company in (env['res.company'].search([]) if categories else []):
        products = env['product.product'].with_company(company).with_context(active_test=False).search([
            ('categ_id', 'child_of', categories.ids), ('standard_price', '!=', 0),
        ])
        for product in products:
            if product.qty_available:
                continue
            _logger.info("Cost 0 (no stock): %s, was %s", product.display_name, product.standard_price)
            product.standard_price = 0.0
    _carton_variants(env)


# the two cartons of the data and their opening price (tools/gen_cartons.py)
CARTONS = {'pkg_carton_3p_s_std': 33, 'pkg_carton_3p_s_hvy': 42}


def _carton_variants(env):
    """Two carton variants only (3 Ply 300x200x200, Standard L150/F120 and Heavy L200/F120, 42"):
    remove the others of the data with their BoMs and prices (archived when used), and set the
    price of the two (their papers changed). The data loads their BoMs again."""
    template = env.ref('standard_group_demo.pkg_product_carton', raise_if_not_found=False)
    if not template:
        return
    keep = env['product.product']
    for xmlid, price in CARTONS.items():
        variant = env.ref('standard_group_demo.' + xmlid, raise_if_not_found=False)
        if not variant:
            continue
        keep |= variant
        item = env.ref('standard_group_demo.pkg_pricelist_item_' + xmlid[len('pkg_'):], raise_if_not_found=False)
        if item:
            item.fixed_price = price
    # the earlier variants of the data (pkg_carton_<ply>p_<size>_<grade>), not those of the Estimation
    data = env['ir.model.data'].search([
        ('module', '=', 'standard_group_demo'), ('model', '=', 'product.product'),
        ('name', '=like', 'pkg_carton_%'), ('res_id', 'not in', keep.ids),
    ])
    old = env['product.product'].with_context(active_test=False).browse(data.mapped('res_id')).exists()
    if not old:
        return
    _logger.info("Removing %s carton variants: %s", len(old), ', '.join(old.mapped('default_code')))
    env['product.pricelist.item'].with_context(active_test=False).search([('product_id', 'in', old.ids)]).unlink()
    boms = env['mrp.bom'].with_context(active_test=False).search([('product_id', 'in', old.ids)])
    for bom in boms:
        try:
            with env.cr.savepoint():
                bom.unlink()
        except Exception:  # noqa: BLE001 (used by an MO)
            bom.active = False
    old._unlink_or_archive()
    # what is left is used (archived): no xml id, or the end of the update would delete it and fail
    keys = [name[len('pkg_carton_'):] for name in data.mapped('name')]
    domain = [('name', 'in', ['pkg_carton_%s' % k for k in keys] + ['pkg_pricelist_item_carton_%s' % k for k in keys])]
    for k in keys:
        domain = ['|', ('name', '=like', 'pkg_bom_carton_%s%%' % k)] + domain
    env['ir.model.data'].search([('module', '=', 'standard_group_demo')] + domain).unlink()
