from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    hs_code = fields.Char(related='product_id.hs_code', string="HS Code")

    @api.depends('order_id.sale_type')
    def _compute_tax_ids(self):
        """A deemed export is zero-rated: the company's deemed export tax in place of the
        product's taxes (15 % VAT)"""
        super()._compute_tax_ids()
        for line in self.filtered(lambda l: l.order_id.sale_type == 'deemed_export' and not l.display_type):
            tax = line.company_id._deemed_export_tax()
            if tax:
                line.tax_ids = tax
