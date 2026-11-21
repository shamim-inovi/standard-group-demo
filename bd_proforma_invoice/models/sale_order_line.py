from odoo import fields, models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    hs_code = fields.Char(related='product_id.hs_code', string="HS Code")

    def _get_sale_order_line_multiline_description_sale(self):
        """The carton specification first, then the usual description"""
        description = super()._get_sale_order_line_multiline_description_sale()
        spec = self.product_id.carton_spec
        if spec and spec not in (description or ''):
            description = '\n'.join(filter(None, [spec, description]))
        return description
