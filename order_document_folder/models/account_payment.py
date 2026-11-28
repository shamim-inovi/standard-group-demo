from odoo import models


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    def _order_documents_order(self):
        """The order of the first invoice or bill this payment pays"""
        self.ensure_one()
        for move in (self.reconciled_bill_ids | self.reconciled_invoice_ids).sorted('id'):
            if order := move._order_documents_order():
                return order
        return self.env['sale.order']
