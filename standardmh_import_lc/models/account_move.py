from odoo import fields, models


def _check_import_lcs_paid(env, bills):
    """The accepted import LCs of these vendor bills' POs: paid once every bill of the PO is"""
    bills = bills.filtered(lambda m: m.move_type == 'in_invoice')
    if not bills or bills.env.context.get('import_lc_settling'):
        # settling: the LC matches its own payments with the bill and closes itself
        return
    env.flush_all()  # the bills' payment state is computed in SQL from the payments just posted
    orders = bills.line_ids.purchase_line_id.order_id
    if orders:
        env['purchase.import.lc'].sudo().search(
            [('order_id', 'in', orders.ids), ('state', '=', 'accepted')])._check_bills_paid()


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    def reconcile(self):
        """A payment reconciled with a PO's vendor bill (registered, or matched in the bank)"""
        results = super().reconcile()
        _check_import_lcs_paid(self.env, self.move_id)
        return results


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    def action_post(self):
        """A payment without a journal entry (no outstanding account on its journal) marks its
        bills in payment without any reconciliation"""
        results = super().action_post()
        _check_import_lcs_paid(self.env, self.invoice_ids)
        return results


class AccountMove(models.Model):
    _inherit = 'account.move'

    def write(self, vals):
        """The payment register links a payment without a journal entry to its bills
        (matched_payment_ids) after posting it: the bill is then in payment"""
        results = super().write(vals)
        if 'matched_payment_ids' in vals:
            _check_import_lcs_paid(self.env, self)
        return results


class AccountPaymentImportLc(models.Model):
    """A payment of an import LC (the margin to the bank, the payment at sight or at maturity):
    linked to the LC and to its purchase order as soon as it is made"""
    _inherit = 'account.payment'

    import_lc_id = fields.Many2one('purchase.import.lc', string='Import LC', index='btree_not_null',
                                   readonly=True, copy=False)
    purchase_order_id = fields.Many2one('purchase.order', string='Purchase Order', index='btree_not_null',
                                        readonly=True, copy=False)
    lc_payment_kind = fields.Selection([('margin', 'LC Margin'), ('balance', 'LC Payment')],
                                       string='LC Payment', readonly=True, copy=False)
