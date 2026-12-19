from odoo import api, fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    po_approval_enabled = fields.Boolean(
        string="PO Approval",
        help="Purchase orders are confirmed (and sent to the supplier) only once every PO Approval Step approved")
    lc_maturity_reminder_days = fields.Integer(
        string="LC Maturity Reminder (days)", default=7,
        help="An accepted import LC reminds the Procurement Managers this many days before its maturity")
    lc_margin_percent = fields.Float(
        string="LC Margin (%)", default=10.0, digits=(5, 2),
        help="The default margin of a new import LC: the part of its value the bank takes when it opens it")
    lc_document_ids = fields.One2many(
        'res.company.lc.document', 'company_id', string="Company Papers",
        help="The company's papers every import LC needs (IRC, ERC, TIN, BIN, bond licence...): uploaded once, "
             "linked on each LC's Documents")
    lc_document_count = fields.Integer(string="Company Papers Uploaded", compute='_compute_lc_document_count')

    @api.depends('lc_document_ids.file')
    def _compute_lc_document_count(self):
        for company in self:
            company.lc_document_count = len(company.lc_document_ids.filtered('file'))

    def action_view_lc_documents(self):
        """The Company Papers list, one line per paper type (made when missing), to upload the PDFs"""
        self.ensure_one()
        types = self.env['purchase.import.lc.document.type'].search([('company_document', '=', True)])
        missing = types - self.lc_document_ids.type_id
        if missing:
            self.env['res.company.lc.document'].create([
                {'company_id': self.id, 'type_id': doc_type.id} for doc_type in missing])
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Company Papers of %s", self.name),
            'res_model': 'res.company.lc.document',
            'view_mode': 'list',
            'domain': [('company_id', '=', self.id)],
            'context': {'default_company_id': self.id},
        }
