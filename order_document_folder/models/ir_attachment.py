import logging

from odoo import api, models

_logger = logging.getLogger(__name__)

# the models whose files go to their order's folder (stock.landed.cost: when installed)
ORDER_DOCUMENT_MODELS = (
    'sale.order', 'purchase.order', 'stock.picking', 'account.move', 'account.payment', 'stock.landed.cost',
)


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    @api.model_create_multi
    def create(self, vals_list):
        attachments = super().create(vals_list)
        if not self.env.context.get('no_document'):
            attachments._order_documents_file()
        return attachments

    def write(self, vals):
        result = super().write(vals)
        if ('res_model' in vals or 'res_id' in vals) and not self.env.context.get('no_document'):
            self._order_documents_file()
        return result

    @api.model
    def _order_documents_models(self):
        """The models whose files go to their order's folder (installed ones); other modules add
        theirs (their records answer _order_documents_order)"""
        return [m for m in ORDER_DOCUMENT_MODELS if m in self.env]

    def _order_documents_record_order(self, record):
        """The sales or purchase order a record of ORDER_DOCUMENT_MODELS belongs to, if any"""
        if record._name == 'stock.landed.cost':
            for picking in record.picking_ids:
                if order := picking._order_documents_order():
                    return order
            return record.vendor_bill_id._order_documents_order() if record.vendor_bill_id else False
        return record._order_documents_order()

    def _order_documents_file(self):
        """File the attachments of an order, its transfers, invoices, payments and landed costs in
        the order's folder: a document in that folder (made, or moved there from another folder,
        e.g. the journal's)."""
        models = self._order_documents_models()
        attachments = self.sudo().filtered(
            lambda a: a.res_model in models and a.res_id and not a.res_field and a.res_model in self.env)
        if not attachments:
            return
        Document = self.env['documents.document'].sudo().with_context(active_test=False)
        documents = Document.search([('attachment_id', 'in', attachments.ids)]).grouped('attachment_id')
        vals_list = []
        for (res_model, res_id), files in attachments.grouped(lambda a: (a.res_model, a.res_id)).items():
            record = self.env[res_model].sudo().browse(res_id).exists()
            order = record and self._order_documents_record_order(record)
            if not order:
                continue
            folder = order._order_documents_folder()
            for attachment in files:
                document = documents.get(attachment)
                if document:
                    if document.folder_id != folder or not document.active:
                        document.write({'folder_id': folder.id, 'active': True})
                    continue
                vals_list.append({
                    'attachment_id': attachment.id,
                    'name': attachment.name,
                    'folder_id': folder.id,
                    'company_id': folder.company_id.id,
                    'owner_id': False,
                    'partner_id': order.partner_id.id,
                    'access_internal': folder.access_internal,
                    'access_via_link': 'none',
                    'is_access_via_link_hidden': True,
                })
        if vals_list:
            Document.with_context(no_document=True).create(vals_list)

    @api.model
    def _order_documents_file_existing(self):
        attachments = self.sudo().search([
            ('res_model', 'in', self._order_documents_models()),
            ('res_id', '!=', False), ('res_field', '=', False),
        ])
        attachments._order_documents_file()
        _logger.info("Order document folders: %s existing attachment(s) checked", len(attachments))
