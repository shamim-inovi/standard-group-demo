from odoo import api, models

# the supplier's files of a purchase order, filed in the order's Documents folder too
# (order_document_folder): its Proforma Invoices, its import LC and the LC's documents (shipping
# documents uploaded on the portal, the LC copy), its claims
SG_ORDER_DOCUMENT_MODELS = (
    'purchase.supplier.pi', 'purchase.import.lc', 'purchase.import.lc.document', 'purchase.supplier.claim',
)


class IrAttachment(models.Model):
    _inherit = 'ir.attachment'

    @api.model
    def _order_documents_models(self):
        return super()._order_documents_models() + [m for m in SG_ORDER_DOCUMENT_MODELS if m in self.env]


class PurchaseSupplierPi(models.Model):
    _inherit = 'purchase.supplier.pi'

    def _order_documents_order(self):
        return self.order_id


class PurchaseImportLc(models.Model):
    _inherit = 'purchase.import.lc'

    def _order_documents_order(self):
        return self.order_id


class PurchaseSupplierClaim(models.Model):
    _inherit = 'purchase.supplier.claim'

    def _order_documents_order(self):
        return self.purchase_id


class PurchaseImportLcDocument(models.Model):
    """An LC document keeps its file in a field (not a Documents file): an attached copy of it
    goes to the order's folder. Documents linked from elsewhere (the PO's quotation or PI, the
    company's papers) are filed there already, or are the company's."""
    _inherit = 'purchase.import.lc.document'

    def _order_documents_order(self):
        return self.lc_id.order_id

    def _sg_file_in_order_folder(self):
        Attachment = self.env['ir.attachment'].sudo()
        for document in self.sudo().filtered(lambda d: not d.source and d.file):
            existing = Attachment.search([('res_model', '=', document._name), ('res_id', '=', document.id),
                                          ('res_field', '=', False)])
            name = document.file_name or document.type_id.name
            data = document._attachments()[:1].raw
            if not data:
                continue
            data = bytes(data)
            if existing.filtered(lambda a: a.checksum == Attachment._compute_checksum(data)):
                continue
            Attachment.create({'name': name, 'raw': data, 'res_model': document._name, 'res_id': document.id})

    @api.model_create_multi
    def create(self, vals_list):
        documents = super().create(vals_list)
        documents._sg_file_in_order_folder()
        return documents

    def write(self, vals):
        result = super().write(vals)
        if 'file' in vals:
            self._sg_file_in_order_folder()
        return result
