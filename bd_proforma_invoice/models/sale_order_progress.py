from odoo import api, fields, models
from odoo.tools.misc import formatLang


class SaleOrder(models.Model):
    """How far a confirmed order is delivered and invoiced, on the orders list: "6,000 / 10,000"
    (the goods' quantities) and "$ 1,000.00 / $ 5,750.00" (the invoiced amount, taxes included,
    credit notes deducted, against the order's total)"""
    _inherit = 'sale.order'

    delivery_progress = fields.Char(string="Delivered", compute='_compute_progress')
    delivered_percent = fields.Float(compute='_compute_progress')
    invoice_progress = fields.Char(string="Invoiced", compute='_compute_progress')
    invoiced_percent = fields.Float(compute='_compute_progress')

    def _progress_goods_lines(self):
        """The goods of the order: not the sections and notes, the delivery charge, the down
        payments or the services"""
        self.ensure_one()
        return self.order_line.filtered(
            lambda l: not l.display_type and not l.is_delivery and not l.is_downpayment
            and l.product_id.type == 'consu')

    @api.model
    def _progress_qty(self, qty):
        return '{:,.0f}'.format(qty) if qty == int(qty) else '{:,.2f}'.format(qty)

    @api.depends('state', 'order_line.qty_delivered', 'order_line.product_uom_qty',
                 'order_line.amount_invoiced', 'amount_total')
    def _compute_progress(self):
        for order in self:
            if order.state != 'sale':
                order.delivery_progress = order.invoice_progress = False
                order.delivered_percent = order.invoiced_percent = 0.0
                continue
            goods = order._progress_goods_lines()
            ordered = sum(goods.mapped('product_uom_qty'))
            delivered = sum(goods.mapped('qty_delivered'))
            order.delivery_progress = goods and '%s / %s' % (
                self._progress_qty(delivered), self._progress_qty(ordered)) or False
            order.delivered_percent = ordered and delivered / ordered * 100 or 0.0
            invoiced = order.amount_invoiced
            order.invoice_progress = '%s / %s' % (
                formatLang(self.env, invoiced, currency_obj=order.currency_id),
                formatLang(self.env, order.amount_total, currency_obj=order.currency_id))
            order.invoiced_percent = order.amount_total and invoiced / order.amount_total * 100 or 0.0
