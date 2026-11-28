from odoo import models


class SaleOrder(models.Model):
    _name = 'sale.order'
    _inherit = ['sale.order', 'order.documents.mixin']
    _order_documents_parent_xmlid = 'order_document_folder.folder_sale_orders'

    def _order_documents_order(self):
        return self
