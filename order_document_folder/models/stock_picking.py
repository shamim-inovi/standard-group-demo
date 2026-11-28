from odoo import models


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def _order_documents_order(self):
        """A receipt or a vendor return: its purchase order; a delivery or a customer return: its
        sales order (a dropship has both: the purchase order)"""
        self.ensure_one()
        return self.purchase_id[:1] or self.sale_id
