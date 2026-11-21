from odoo import fields, models


class AccountPaymentTerm(models.Model):
    _inherit = 'account.payment.term'

    lc_type = fields.Selection(
        [('sight', "At sight"), ('usance', "Deferred / usance")], string="LC Type",
        help="Set for a payment by irrevocable local back-to-back LC: printed on the Proforma Invoice.")
    lc_tenor_days = fields.Integer(string="Tenor (days)")
    lc_tenor_basis = fields.Selection(
        [('acceptance', "From the date of acceptance"),
         ('delivery', "From the delivery date"),
         ('challan', "From the delivery challan date")],
        string="Tenor Basis", default='acceptance')

    def _get_lc_payment_text(self):
        """The payment clause of a Proforma Invoice, or '' when this is no LC payment term"""
        self.ensure_one()
        if self.lc_type == 'sight':
            return self.env._("Payment by irrevocable local back-to-back LC at sight.")
        if self.lc_type == 'usance':
            basis = {
                'acceptance': self.env._("the date of acceptance"),
                'delivery': self.env._("the delivery date"),
                'challan': self.env._("the delivery challan date"),
            }.get(self.lc_tenor_basis) or self.env._("the date of acceptance")
            return self.env._("Payment by irrevocable local back-to-back LC, %(days)s days deferred from %(basis)s.",
                              days=self.lc_tenor_days, basis=basis)
        return ''
