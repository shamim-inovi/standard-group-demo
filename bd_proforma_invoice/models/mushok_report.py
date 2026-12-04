from odoo import api, models


class ReportMushok63(models.AbstractModel):
    """The Mushok 6.3: not printed without the seller's and the buyer's BIN"""
    _name = 'report.bd_proforma_invoice.report_mushok_63'
    _description = "Mushok 6.3 (VAT Tax Invoice)"

    @api.model
    def _get_report_values(self, docids, data=None):
        docs = self.env['account.move'].browse(docids)
        docs._mushok_check()
        return {'doc_ids': docids, 'doc_model': 'account.move', 'docs': docs, 'data': data}
