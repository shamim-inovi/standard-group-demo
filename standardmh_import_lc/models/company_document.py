from odoo import api, fields, models


class ResCompanyLcDocument(models.Model):
    """A paper of the company that every import LC needs (IRC, ERC, TIN, BIN, bond licence...):
    uploaded once on the company (its Company Papers smart button) and linked on each LC's
    Documents. A new file replaces the one on the LCs not yet submitted to the bank."""
    _name = 'res.company.lc.document'
    _description = 'Company Paper for Import LCs'
    _order = 'sequence, id'

    company_id = fields.Many2one('res.company', required=True, index=True, ondelete='cascade',
                                 default=lambda self: self.env.company)
    type_id = fields.Many2one('purchase.import.lc.document.type', string='Paper', required=True,
                              domain="[('company_document', '=', True)]")
    sequence = fields.Integer(related='type_id.sequence', store=True)
    file = fields.Binary(attachment=True)
    file_name = fields.Char()
    note = fields.Char(help="The number, the validity or anything worth knowing about this paper")

    _type_unique = models.Constraint('UNIQUE(company_id, type_id)', "The company has one file of each paper.")

    def _attachment(self):
        """The ir.attachment of the paper's file"""
        self.ensure_one()
        return self.env['ir.attachment'].sudo().search(
            [('res_model', '=', self._name), ('res_field', '=', 'file'), ('res_id', '=', self.id)], limit=1)

    def _sync_import_lcs(self, companies):
        lcs = self.env['purchase.import.lc'].sudo().search(
            [('company_id', 'in', companies.ids), ('state', '!=', 'cancelled')])
        lcs._sync_linked_documents()

    @api.model_create_multi
    def create(self, vals_list):
        papers = super().create(vals_list)
        self._sync_import_lcs(papers.company_id)
        return papers

    def write(self, vals):
        companies = self.company_id
        result = super().write(vals)
        self._sync_import_lcs(companies | self.company_id)
        return result

    def unlink(self):
        companies = self.company_id
        result = super().unlink()
        self._sync_import_lcs(companies)
        return result
