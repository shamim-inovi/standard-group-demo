from odoo import api, fields, models
from odoo.exceptions import UserError

# the methods the comment wizard may call, per model: (record, comment)
ALLOWED = {
    'purchase.order': {'_reject'},
    'purchase.import.lc': {'_reject', '_cancel'},
    'purchase.supplier.pi': {'_request_amendment'},
}


class ProcurementCommentWizard(models.TransientModel):
    """A mandatory comment for a decision: reject a PO or an LC, ask the supplier to amend a PI,
    cancel an LC"""
    _name = 'procurement.comment.wizard'
    _description = 'Comment'

    res_model = fields.Char(required=True)
    res_id = fields.Integer(required=True)
    method = fields.Char(required=True)
    button_label = fields.Char()
    comment = fields.Text(required=True)

    @api.model
    def _open(self, record, method, title, button_label):
        return {
            'type': 'ir.actions.act_window',
            'name': title,
            'res_model': self._name,
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_res_model': record._name, 'default_res_id': record.id,
                        'default_method': method, 'default_button_label': button_label},
        }

    def action_confirm(self):
        self.ensure_one()
        if self.method not in ALLOWED.get(self.res_model, ()):
            raise UserError(self.env._("Not allowed."))
        if not (self.comment or '').strip():
            raise UserError(self.env._("A comment is required."))
        record = self.env[self.res_model].browse(self.res_id).exists()
        record.check_access('read')
        getattr(record, self.method)(self.comment.strip())
        return {'type': 'ir.actions.act_window_close'}
