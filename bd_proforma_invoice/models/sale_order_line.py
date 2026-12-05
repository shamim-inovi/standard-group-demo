from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    hs_code = fields.Char(related='product_id.hs_code', string="HS Code")
    buyer_received_qty = fields.Float(
        string="Received by Buyer", digits='Product Unit', copy=False, readonly=True,
        help="What the buyer says it received (Amendment Requested > Quantity mismatch)")
    buyer_short_qty = fields.Float(
        string="Short Received", digits='Product Unit', compute='_compute_buyer_short_qty',
        help="Delivered but not received by the buyer: credited by the order's shortage credit notes")

    @api.depends('qty_delivered', 'buyer_received_qty', 'order_id.buyer_qty_recorded')
    def _compute_buyer_short_qty(self):
        for line in self:
            line.buyer_short_qty = max(line.qty_delivered - line.buyer_received_qty, 0.0) \
                if line.order_id.buyer_qty_recorded else 0.0

    @api.depends('order_id.sale_type')
    def _compute_tax_ids(self):
        """A deemed export is zero-rated: the company's deemed export tax in place of the
        product's taxes (15 % VAT)"""
        super()._compute_tax_ids()
        for line in self.filtered(lambda l: l.order_id.sale_type == 'deemed_export' and not l.display_type):
            tax = line.company_id._deemed_export_tax()
            if tax:
                line.tax_ids = tax
