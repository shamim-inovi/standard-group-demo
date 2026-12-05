from odoo import fields, models
from odoo.tools import float_round


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    bd_vehicle = fields.Char(string="Vehicle Type & No", copy=False,
                             help="The vehicle carrying the goods (e.g. Covered Van, Dhaka Metro-U 11-2233): "
                                  "printed on the Mushok 6.3 of the invoice.")
    bd_driver = fields.Char(string="Driver", copy=False,
                            help="The driver's name and mobile number, printed on the Delivery Challan.")
    bd_gross_weight = fields.Float(string="Gross Weight (kg)", digits='Stock Weight', copy=False,
                                   help="Printed on the Packing List. Empty: the net weight of the goods.")

    def _bd_order(self):
        """The sales order of the delivery"""
        self.ensure_one()
        return self.sale_id or self.move_ids.sale_line_id.order_id[:1]

    def _bd_buyer(self):
        """The buyer (consignee): the order's customer, else the delivery's partner"""
        self.ensure_one()
        return (self._bd_order().partner_id or self.partner_id).commercial_partner_id

    def _bd_doc_lines(self):
        """The goods of the Delivery Challan and the Packing List, one dict per product: the
        ordered and delivered quantities, the bundles (the product's packaging in the same unit
        family, e.g. Bundle of 25 pcs: full bundles and loose pieces), the net weight and the
        volume"""
        self.ensure_one()
        moves = self.move_ids.filtered(lambda m: m.state != 'cancel' and m.product_id)
        lines = []
        for move in moves:
            qty = move.quantity if move.state == 'done' or move.quantity else move.product_uom_qty
            if not qty:
                continue
            product = move.product_id
            sale_line = move.sale_line_id
            pack = product.uom_ids.filtered(
                lambda u, m=move: u._has_common_reference(m.uom_id) and u.factor > m.uom_id.factor)[:1]
            per_pack = pack and float_round(pack._compute_quantity(1, move.uom_id, round=False), 4) or 0
            bundles = int(qty // per_pack) if per_pack else 0
            qty_base = move.uom_id._compute_quantity(qty, product.uom_id, round=False)
            lines.append({
                'product': product,
                'name': product.display_name,
                'description': sale_line.name if sale_line and sale_line.name != product.display_name else '',
                'hs_code': product.hs_code or '',
                'uom': move.uom_id.name,
                'ordered': sale_line.product_uom_id._compute_quantity(sale_line.product_uom_qty, move.uom_id)
                if sale_line else move.product_uom_qty,
                'quantity': qty,
                'pack': pack.name if pack else '',
                'per_pack': per_pack,
                'bundles': bundles,
                'loose': float_round(qty - bundles * per_pack, 4) if per_pack else 0,
                'net_weight': qty_base * product.weight,
                'volume': qty_base * product.volume,
            })
        return lines

    def _bd_qty(self, qty):
        """A quantity as printed: whole units without decimals"""
        return '{:,.0f}'.format(qty) if qty == int(qty) else '{:,.3f}'.format(qty).rstrip('0')
