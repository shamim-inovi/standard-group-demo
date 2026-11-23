from odoo import fields, models


class ProductAttribute(models.Model):
    _inherit = 'product.attribute'

    display_single_value = fields.Boolean(
        string="Show a Single Value",
        help="Show this attribute in the variant's name and Attributes even when the product has "
             "only one value of it (Odoo hides them otherwise): the carton's ply and size.",
    )


class ProductTemplateAttributeValue(models.Model):
    _inherit = 'product.template.attribute.value'

    def _is_from_single_value_line(self, only_active=True):
        if self.attribute_id.display_single_value:
            return False
        return super()._is_from_single_value_line(only_active=only_active)


class ProductProduct(models.Model):
    _inherit = 'product.product'

    # the variant's Attributes: also the single values of the attributes always shown
    product_template_variant_value_ids = fields.Many2many(
        domain=['|', ('attribute_line_id.value_count', '>', 1),
                ('attribute_id.display_single_value', '=', True)],
    )
