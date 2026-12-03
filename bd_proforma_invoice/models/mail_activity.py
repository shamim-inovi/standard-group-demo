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
