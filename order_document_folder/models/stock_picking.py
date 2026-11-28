from odoo import models


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def _order_documents_order(self):
        """A receipt or a vendor return: its purchase order; a delivery or a customer return: its
        sales order (a dropship has both: the purchase order). A step in the middle of a chain
        (quality control, store, pick, pack, a manufacturing order's pickings): the purchase order
        of the receipt it comes from, else the sales order of the delivery it goes to."""
        self.ensure_one()
        order = self.purchase_id[:1] or self.sale_id
        if order or not self.move_ids:
            return order
        Move = self.env['stock.move']
        origins = Move.browse(self.move_ids._rollup_move_origs()) - self.move_ids
        order = origins.purchase_line_id.order_id.sorted('id')[:1]
        if order:
            return order
        destinations = Move.browse(self.move_ids._rollup_move_dests()) - self.move_ids
        return destinations.sale_line_id.order_id.sorted('id')[:1]
