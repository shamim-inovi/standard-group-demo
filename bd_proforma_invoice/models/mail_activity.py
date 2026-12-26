import io

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools.mimetypes import guess_mimetype
from odoo.tools.pdf import merge_pdf

UPLOAD_ACTIVITY = 'mail.mail_activity_data_upload_document'


class MailActivity(models.Model):
    _inherit = 'mail.activity'

    deemed_doc_key = fields.Char(string="Deemed Export Document", readonly=True, index='btree_not_null',
                                 help="The document of the deemed export flow this activity asks for "
                                      "(customer_po, btb_lc, ud, up, mushok): done when it is uploaded.")


class DeemedDocumentActivityMixin(models.AbstractModel):
    """Upload Document activities, one per document key, done when the document is there"""
    _name = 'deemed.document.activity.mixin'
    _description = "Deemed Export Document Activities"

    def _deemed_file_labels(self):
        """{binary field: label} of the documents uploaded on the record"""
        return {}

    def _deemed_activities(self, key):
        return self.activity_ids.filtered(lambda a: a.deemed_doc_key == key)

    def _deemed_schedule(self, key, summary, deadline, user):
        for record in self:
            if not record._deemed_activities(key):
                record.activity_schedule(
                    UPLOAD_ACTIVITY, date_deadline=deadline, summary=summary,
                    user_id=(user or self.env.user).id, deemed_doc_key=key)

    def _deemed_done(self, key):
        self._deemed_activities(key).action_feedback(feedback=self.env._("Uploaded."))

    def _deemed_cancel(self, keys=None):
        self.activity_ids.filtered(
            lambda a: a.deemed_doc_key and (keys is None or a.deemed_doc_key in keys)).unlink()

    def _deemed_file_copies(self, fields_labels, body=None):
        """A copy of each uploaded document in the chatter (a file of the record, not of its
        field), so that it is found with the record's attachments and, with Documents, filed in
        the record's folder. `fields_labels`: {binary field: label}. A file there already (the
        same content on the record) is not copied again."""
        Attachment = self.env['ir.attachment'].sudo()
        for record in self:
            files = []
            for field, label in fields_labels.items():
                value = record[field]
                if not value:
                    continue
                content = bytes(value)
                filename_field = field.removesuffix('_file') + '_filename'
                name = (filename_field in record._fields and record[filename_field]) or label
                checksum = Attachment._compute_checksum(content)
                if Attachment.search_count([('res_model', '=', record._name), ('res_id', '=', record.id),
                                            ('res_field', '=', False), ('checksum', '=', checksum)], limit=1):
                    continue
                files.append((label, name, content))
            if files:
                record.message_post(
                    body=body or self.env._("Uploaded: %s", ', '.join(
                        '%s (%s)' % (label, name) for label, name, _content in files)),
                    attachments=[(name, content) for _label, name, content in files],
                    message_type='comment', subtype_xmlid='mail.mt_note')

    # ---- the documents as PDF ------------------------------------------------------------

    @api.model
    def _export_file_pdf(self, value, name):
        """An uploaded file (a BinaryValue) as a PDF: a PDF as it is, an image converted"""
        raw = bytes(value)
        mimetype = guess_mimetype(raw)
        if mimetype == 'application/pdf':
            return raw
        if mimetype.startswith('image/'):
            from PIL import Image  # noqa: PLC0415
            buffer = io.BytesIO()
            image = Image.open(io.BytesIO(raw)).convert('RGB')
            # an A4 page wide (8.27 inches)
            image.save(buffer, 'PDF', resolution=max(image.width / 8.27, 72))
            return buffer.getvalue()
        raise UserError(self.env._("%s: upload a PDF or an image to merge it with the documents.", name))

    def _deemed_file_problem(self, field):
        """Why the file of this field cannot go in the merged PDF (a Word file, a damaged or a
        protected PDF), or False. Tried when it is uploaded, so that it shows before the sending."""
        self.ensure_one()
        value = self[field]
        if not value:
            return False
        label = self._deemed_file_labels().get(field) or self._fields[field].string
        filename_field = field.removesuffix('_file') + '_filename'
        name = '%s (%s)' % (label, self[filename_field]) if self[filename_field] else label
        try:
            merge_pdf([self._export_file_pdf(value, name)])
        except UserError as error:
            return str(error)
        except Exception:  # noqa: BLE001 whatever the PDF or image library says of the file
            return self.env._("%s: the file is damaged or protected, upload it again.", name)
        return False

    @api.model
    def _deemed_render(self, report, records):
        """A report of the records as a PDF; None in test mode (html)"""
        content, report_format = self.env['ir.actions.report']._render_qweb_pdf(report, records.ids)
        return content if report_format == 'pdf' else None
