from odoo import models, fields, api

class ResPartnerBank(models.Model):
    """
    Extends the res.partner.bank model to include additional banking information.

    Fields:
        branch_address (Char): The physical address of the bank branch associated with this bank account.

    Purpose:
        - To store branch-level banking details for suppliers or customers.
        - Enhances financial verification and documentation processes.
    """
    _inherit = 'res.partner.bank'

    branch_address = fields.Char(string='Branch Address')
    # Odoo 19+ has no res.bank: the bank's name and SWIFT/BIC are on the account itself
    # (bank_name, bank_bic). The IBAN the vendor gives at registration is kept here.
    iban = fields.Char(string='IBAN')
