from odoo import fields, models


class OrderDocumentsMixin(models.AbstractModel):
    """A sales or purchase order with its own Documents folder, made with the first file"""
    _name = 'order.documents.mixin'
    _description = 'Order with a Documents folder'
    _order_documents_parent_xmlid = None

    order_documents_folder_id = fields.Many2one(
        'documents.document', string='Documents Folder', copy=False, readonly=True,
        index='btree_not_null', ondelete='set null',
        help="The folder of this order in Documents: the files of the order, its transfers, "
             "invoices and payments")
    order_document_count = fields.Integer(string='Documents', compute='_compute_order_document_count')

    def _compute_order_document_count(self):
        folders = self.order_documents_folder_id
        counts = dict(self.env['documents.document']._read_group(
            [('folder_id', 'in', folders.ids), ('type', '!=', 'folder')],
            groupby=['folder_id'], aggregates=['__count'])) if folders else {}
        for order in self:
            order.order_document_count = counts.get(order.order_documents_folder_id, 0)

    def _order_documents_folder(self):
        """The order's folder, made the first time"""
        self.ensure_one()
        order = self.sudo()
        if order.order_documents_folder_id.exists():
            return order.order_documents_folder_id
        parent = self.env.ref(self._order_documents_parent_xmlid, raise_if_not_found=False)
        folder = self.env['documents.document'].sudo().create({
            'name': order.name,
            'type': 'folder',
            'folder_id': parent.id if parent and parent.active else False,
            'company_id': order.company_id.id,
            'access_internal': 'edit',
            'access_via_link': 'none',
            'res_model': order._name,
            'res_id': order.id,
        })
        order.order_documents_folder_id = folder
        return folder

    def action_open_order_documents(self):
        self.ensure_one()
        return self._order_documents_folder().with_env(self.env).get_record_default_action()
