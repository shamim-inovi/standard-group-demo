from odoo import fields, models


class ResCompany(models.Model):
    """The seller, LC beneficiary. Its BIN is the company's Tax ID (`vat`)."""
    _inherit = 'res.company'

    bd_tin = fields.Char(related='partner_id.bd_tin', readonly=False)
    bd_bond_license = fields.Char(related='partner_id.bd_bond_license', readonly=False)
    bd_erc = fields.Char(related='partner_id.bd_erc', readonly=False)
    bd_irc = fields.Char(related='partner_id.bd_irc', readonly=False)
    factory_address = fields.Text(help="The factory's address, printed under the office address on the Proforma Invoice.")
    lc_advising_bank_id = fields.Many2one(
        'res.partner.bank', string="Default Advising Bank",
        domain="[('partner_id', '=', partner_id)]",
        help="The company's account at the bank that advises and receives the LCs: the default "
             "advising (beneficiary's) bank of the Proforma Invoices.")
    deemed_export_tax_id = fields.Many2one(
        'account.tax', string="Deemed Export Tax", domain="[('type_tax_use', '=', 'sale')]",
        help="The sales tax of a deemed export order's lines (zero-rated VAT), in place of the "
             "products' taxes. Empty: the Bangladesh chart's \"0 Export\" tax, when installed.")
    mushok_language = fields.Selection(
        [('both', "Bangla and English"), ('bn', "Bangla"), ('en', "English")],
        string="Mushok 6.3 Language", default='both', required=True,
        help="The labels of the Mushok 6.3 (VAT tax invoice): the NBR form is in Bangla, "
             "the English text helps the buyers who do not read it.")

    def _deemed_export_tax(self):
        """The zero-rated sales tax of the deemed export orders"""
        self.ensure_one()
        if self.deemed_export_tax_id:
            return self.deemed_export_tax_id
        if 'account.chart.template' not in self.env:
            return self.env['account.tax']
        return self.env['account.chart.template'].with_company(self).ref(
            'bd_sale_tax_0', raise_if_not_found=False) or self.env['account.tax']
