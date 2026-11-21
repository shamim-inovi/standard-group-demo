import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ResPartnerBank(models.Model):
    """Odoo 20 has no res.bank: the bank's name (bank_name), address (street...) and SWIFT code
    (bank_bic) are on the account. Add the branch and its Bangladesh routing number."""
    _inherit = 'res.partner.bank'

    branch_name = fields.Char(string="Branch")
    routing_number = fields.Char(help="Bangladesh Bank routing number of the branch (9 digits).")

    @api.constrains('routing_number')
    def _check_routing_number(self):
        for account in self:
            if account.routing_number and not re.fullmatch(r'\d{9}', account.routing_number.strip()):
                raise ValidationError(self.env._("The routing number has 9 digits (e.g. 175260438)."))

    def _get_bank_address(self):
        """The bank (branch) address, on one line"""
        self.ensure_one()
        parts = [self.street, self.street2, ' '.join(filter(None, [self.city, self.zip])),
                 self.state_id.name, self.country_id.name]
        return ', '.join(p for p in parts if p)
