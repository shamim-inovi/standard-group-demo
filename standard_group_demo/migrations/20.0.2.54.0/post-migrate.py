import logging

from odoo import SUPERUSER_ID, api
from odoo.fields import Command

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Before 20.0.2.54.0 every update set the carton's attribute values back to the data's: the
    sizes and grades the Estimation inserted were taken off, their variants archived (or deleted
    when nothing used them). Link those values again (only their own combinations, as Insert
    into Product does) and restore the archived variants. A deleted one is inserted again from its
    saved estimation (Insert into Product)."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    restore_estimated_cartons(env)


def restore_estimated_cartons(env):
    template = env.ref('standard_group_demo.pkg_product_carton', raise_if_not_found=False)
    if not template:
        return
    PTAV = env['product.template.attribute.value'].with_context(active_test=False)
    lost = PTAV.search([('product_tmpl_id', '=', template.id), ('carton_estimated', '=', True),
                        ('ptav_active', '=', False)])
    for line in lost.attribute_line_id:
        values = lost.filtered(lambda v: v.attribute_line_id == line).product_attribute_value_id
        line.with_context(create_product_product=False).write(
            {'value_ids': [Command.link(value.id) for value in values]})
    archived = template.with_context(active_test=False).product_variant_ids.filtered(
        lambda p: not p.active and p.product_template_attribute_value_ids.filtered('carton_estimated')
        and all(p.product_template_attribute_value_ids.mapped('ptav_active')))
    archived.write({'active': True})
    if lost or archived:
        _logger.info("Estimated cartons restored: values %s, variants %s",
                     lost.mapped('name'), archived.mapped('display_name'))
