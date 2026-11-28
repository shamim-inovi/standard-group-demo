from odoo import models


class PurchaseOrder(models.Model):
    _name = 'purchase.order'
    _inherit = ['purchase.order', 'order.documents.mixin']
    _order_documents_parent_xmlid = 'order_document_folder.folder_purchase_orders'

    def _order_documents_order(self):
        return self
