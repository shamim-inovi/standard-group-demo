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
