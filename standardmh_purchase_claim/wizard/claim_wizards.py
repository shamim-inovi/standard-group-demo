from odoo import api, fields, models


class PurchaseSupplierClaimReply(models.TransientModel):
    """The supplier's reply received by email, recorded by the buyer"""
    _name = 'purchase.supplier.claim.reply'
    _description = "Record the Supplier's Reply to a Claim"

    claim_id = fields.Many2one('purchase.supplier.claim', required=True)
    currency_id = fields.Many2one(related='claim_id.currency_id')
    response = fields.Selection([('accept', 'Accepted'), ('reject', 'Rejected'), ('propose', 'Proposed an amount')],
                                required=True, default='accept')
    amount = fields.Monetary(string='Amount Proposed')
    comment = fields.Text()

    def action_confirm(self):
        self.ensure_one()
        self.claim_id._register_reply(self.response, self.amount, self.comment)


class PurchaseSupplierClaimSettle(models.TransientModel):
    _name = 'purchase.supplier.claim.settle'
    _description = 'Settle a Supplier Claim'

    claim_id = fields.Many2one('purchase.supplier.claim', required=True)
    currency_id = fields.Many2one(related='claim_id.currency_id')
    settlement_type = fields.Selection([
        ('credit_note', 'Credit Note'), ('partial', 'Partial (credit note)'),
        ('replacement', 'Replacement'), ('rejected', 'Rejected'),
    ], required=True, default='credit_note')
    amount = fields.Monetary(string='Settled Amount', compute='_compute_amount', store=True, readonly=False)
    replacement_price = fields.Selection(
        [('zero', 'Free of charge'), ('order', "At the PO's price")], default='zero', string='Replacement Price')
    comment = fields.Text()

    @api.depends('claim_id', 'settlement_type')
    def _compute_amount(self):
        for wizard in self:
            claim = wizard.claim_id
            wizard.amount = claim.supplier_amount if claim.supplier_response == 'propose' else claim.amount_claimable

    def action_confirm(self):
        self.ensure_one()
        self.claim_id._settle(self.settlement_type, self.amount, self.comment, self.replacement_price)
