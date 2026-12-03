from odoo import fields, models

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
