from odoo import fields, models, _
from odoo.exceptions import UserError
from odoo.tools import float_compare


class PurchaseOrder(models.Model):
    """
    Comparative Statement (CS): the quotations of one requisition side by side, one column per
    vendor (cheapest first), one row per product, with the totals, the terms, the scores and the
    recommendation, to sign. Printed from the requisition, or from selected quotations / purchase
    orders (Print menu).
    """
    _inherit = 'purchase.order'

    def _get_comparative_statement(self):
        """The values of the Comparative Statement of these quotations (the report's template)"""
        orders = self.exists()
        if not orders:
            raise UserError(_("Select the quotations to compare."))
        rfp = orders.rfp_id
        if len(rfp) > 1 or (rfp and orders.filtered(lambda o: not o.rfp_id)):
            raise UserError(_("A Comparative Statement compares the quotations of one requisition: "
                              "select quotations of one requisition."))
        # each quotation in its own currency; compared (ranks, lowest prices) in the company's,
        # at today's rate
        company = orders[0].company_id or self.env.company
        currency = company.currency_id
        mixed = any(order.currency_id != currency for order in orders)

        vendors = []
        for order in orders:
            lines = order.order_line.filtered(lambda l: not l.display_type)
            delivery = sum(lines.mapped('delivery_charge'))
            grand_total = order.amount_total + delivery
            vendors.append({
                'order': order,
                'currency': order.currency_id,
                'lines': lines,
                'delivery': delivery,
                'grand_total': grand_total,
                'grand_total_cc': order._to_company_currency(grand_total),
                # 1 unit of the quotation's currency in the company's
                'rate': order._to_company_currency(1.0) if order.currency_id != currency else 0.0,
            })
        vendors.sort(key=lambda v: (v['grand_total_cc'], v['order'].id))
        for rank, vendor in enumerate(vendors, start=1):
            vendor['rank'] = 'L%d' % rank

        # the products: the requisition's lines, else every product quoted
        rows = []
        if rfp:
            for line in rfp.product_line_ids:
                rows.append({
                    'product': line.product_id,
                    # the description defaults to the product's name: not twice
                    'description': line.description if line.description and line.description.strip() not in (
                        line.product_id.name, line.product_id.display_name) else '',
                    'qty': line.product_qty,
                    'uom': line.product_uom.name or line.product_id.uom_id.name,
                })
        else:
            seen = self.env['product.product']
            for vendor in vendors:
                for line in vendor['lines']:
                    if line.product_id and line.product_id not in seen:
                        seen |= line.product_id
                        rows.append({
                            'product': line.product_id,
                            'description': '',
                            'qty': line.product_qty,
                            'uom': line.uom_id.name,
                        })
        for row in rows:
            cells = []
            for vendor in vendors:
                lines = vendor['lines'].filtered(lambda l: l.product_id == row['product'])
                qty = sum(lines.mapped('product_qty'))
                price_unit = lines[:1].price_unit if lines else 0.0
                cells.append({
                    'quoted': bool(lines),
                    'currency': vendor['currency'],
                    'price_unit': price_unit,
                    'price_unit_cc': vendor['order']._to_company_currency(price_unit) if lines else 0.0,
                    'subtotal': sum(lines.mapped('price_subtotal')),
                    'qty_differs': bool(lines) and float_compare(qty, row['qty'], precision_digits=3) != 0,
                    'qty': qty,
                    'lowest': False,
                })
            quoted = [c['price_unit_cc'] for c in cells if c['quoted']]
            if len(quoted) > 1:
                for cell in cells:
                    cell['lowest'] = cell['quoted'] and float_compare(
                        cell['price_unit_cc'], min(quoted), precision_rounding=currency.rounding) == 0
            row['cells'] = cells

        lowest = vendors[0]
        recommended = [v for v in vendors if v['order'].recommended]
        accepted = [v for v in vendors if v['order'].state in ('to approve', 'purchase')]
        return {
            'company': company,
            'rfp': rfp,
            'currency': currency,
            'mixed_currencies': mixed,
            'rate_date': fields.Date.context_today(self),
            'vendors': vendors,
            'rows': rows,
            'lowest': lowest if len(vendors) > 1 else False,
            'recommended': recommended,
            'accepted': accepted[0] if accepted else False,
            'prepared_by': self.env.user,
        }
