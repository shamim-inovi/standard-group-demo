from odoo import fields, models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    hs_code = fields.Char(related='product_id.hs_code', string="HS Code")
