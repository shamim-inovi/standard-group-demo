from odoo import models


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _order_documents_order(self):
        """A vendor bill or refund: its purchase order; an invoice or credit note: its sales order;
        a landed cost bill (freight, insurance, C&F...): the order of the receipts it is spread on.
        Several orders: the first one."""
        self.ensure_one()
        lines = self.invoice_line_ids
        purchases = lines.purchase_line_id.order_id
        sales = lines.sale_line_ids.order_id
        orders = (purchases or sales) if self.is_purchase_document(include_receipts=True) else (sales or purchases)
        if not orders and 'landed_costs_ids' in self._fields:
            for picking in self.landed_costs_ids.picking_ids:
                if order := picking._order_documents_order():
                    return order
        return orders.sorted('id')[:1]

    def write(self, vals):
        result = super().write(vals)
        if vals.get('message_main_attachment_id') and not self.env.context.get('no_document'):
            # documents_account files the main attachment of a bill in its journal's folder
            self.env['ir.attachment'].browse(vals['message_main_attachment_id'])._order_documents_file()
        return result
