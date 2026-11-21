from odoo import fields, models
from odoo.fields import Command


class ProductTemplateAttributeValue(models.Model):
    _inherit = 'product.template.attribute.value'

    carton_estimated = fields.Boolean(
        copy=False,
        help="Added by the carton Estimation: it makes a variant only with the values it was estimated "
             "with, not with every value of the other attributes.")


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    def _filter_combinations_impossible_by_config(self, combination_tuples, ignore_no_variant=False):
        """A combination with a value added by the Estimation is possible only when it is a variant
        already, or the one being estimated (context `carton_combination`): the attributes create
        every variant, the Estimation creates one."""
        combinations = super()._filter_combinations_impossible_by_config(combination_tuples, ignore_no_variant)
        estimated = set(self.attribute_line_ids.product_template_value_ids.filtered('carton_estimated').ids)
        if not estimated:
            yield from combinations
            return
        existing = {frozenset(variant.product_template_attribute_value_ids.ids)
                    for variant in self.with_context(active_test=False).product_variant_ids}
        wanted = frozenset(self.env.context.get('carton_combination') or ())
        for combination in combinations:
            ids = frozenset(combination.ids)
            if not (ids & estimated) or ids in existing or (wanted and wanted <= ids):
                yield combination

    def _carton_ensure_variant(self, values):
        """The variant of this template with these attribute values, created if need be: only that
        one, a missing value is added to its attribute line without the variants of the other
        combinations.

        :param values: product.attribute.value, one per attribute line
        """
        self.ensure_one()
        lines = self.env['product.template.attribute.line']
        added = self.env['product.attribute.value']
        for value in values:
            line = self.attribute_line_ids.filtered(lambda l: l.attribute_id == value.attribute_id)
            if not line:
                raise ValueError(value.attribute_id.display_name)
            if value not in line.value_ids:
                line.with_context(create_product_product=False).write({'value_ids': [Command.link(value.id)]})
                added |= value
            lines |= line
        wanted = lines.product_template_value_ids.filtered(lambda v: v.product_attribute_value_id in values)
        wanted.filtered(lambda v: v.product_attribute_value_id in added).carton_estimated = True
        self.with_context(carton_combination=wanted.ids)._create_variant_ids()
        return self.with_context(active_test=False).product_variant_ids.filtered(
            lambda p: wanted <= p.product_template_attribute_value_ids)[:1]
