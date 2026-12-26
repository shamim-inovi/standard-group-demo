from odoo import api, fields, models


class PurchaseSupplierClaim(models.Model):
    """The result of a shortage claim on an import, in the company's currency: the stock value lost,
    what the supplier's credit note gives back, the net loss. Read from the stock move and the entry,
    so a landed cost billed later or a corrected credit note shows at once. The team's only: never on
    the supplier's portal"""
    _inherit = 'purchase.supplier.claim'

    company_currency_id = fields.Many2one(related='company_id.currency_id', string='Company Currency')
    sg_loss_move_ids = fields.Many2many(
        'stock.move', compute='_compute_sg_result', compute_sudo=True, groups='base.group_user', string='Missing Goods Moves')
    sg_loss_value = fields.Monetary(
        string='Lost Stock Value', compute='_compute_sg_result', compute_sudo=True, groups='base.group_user',
        currency_field='company_currency_id', help="The value of the missing goods that left the stock, as Odoo values them (FIFO)")
    sg_settled_value = fields.Monetary(
        string='Settled (Credit Note)', compute='_compute_sg_result', compute_sudo=True, groups='base.group_user',
        currency_field='company_currency_id', help="The credit note's amount at the exchange rate of its date")
    sg_net_loss = fields.Monetary(
        string='Net Loss', compute='_compute_sg_result', compute_sudo=True, groups='base.group_user',
        currency_field='company_currency_id', help="The lost stock value less the settled amount")
    sg_journal_entry_ids = fields.Many2many(
        'account.move', compute='_compute_sg_result', compute_sudo=True, string='Journal Entries',
        groups='account.group_account_readonly,account.group_account_invoice',
        help="The posted entries of the claim: the loss of the missing goods and the credit note")
    sg_credit_note_state = fields.Selection(
        related='credit_note_id.state', string='Credit Note Status', groups='base.group_user')

    @api.depends('claim_type', 'state', 'picking_id.state', 'line_ids.product_id', 'credit_note_id.state',
                 'credit_note_id.line_ids.balance', 'purchase_id.claim_ids.state', 'purchase_id.claim_ids.picking_id')
    def _compute_sg_result(self):
        for claim in self:
            moves = claim._sg_loss_moves()
            refund = claim.credit_note_id
            claim.sg_loss_move_ids = moves
            claim.sg_journal_entry_ids = (moves.account_move_id | refund).filtered(lambda m: m.state == 'posted')
            claim.sg_loss_value = -sum(moves.mapped('value'))
            claim.sg_settled_value = 0.0 if refund.state == 'cancel' else -sum(refund.invoice_line_ids.mapped('balance'))
            claim.sg_net_loss = claim.sg_loss_value - claim.sg_settled_value

    def action_sg_view_loss_moves(self):
        """Odoo's scrap(s) of the missing goods"""
        self.ensure_one()
        moves = self.sg_loss_move_ids
        form = (self.env.ref('stock.view_scrap_move_form').id, 'form')
        if len(moves) == 1:
            return moves._get_records_action(name=self.env._("Missing Goods"), views=[form])
        views = [(self.env.ref('stock.view_scrap_move_list').id, 'list'), form]
        return moves._get_records_action(name=self.env._("Missing Goods"), views=views)

    def action_sg_view_journal_entries(self):
        """The entry of the loss, and the credit note once posted: one opens directly, more in a list"""
        self.ensure_one()
        entries = self.sg_journal_entry_ids
        form = (self.env.ref('account.view_move_form').id, 'form')
        views = [form] if len(entries) == 1 else [(self.env.ref('account.view_move_tree').id, 'list'), form]
        return entries._get_records_action(name=self.env._("Journal Entries"), views=views)

    def action_sg_view_credit_note(self):
        self.ensure_one()
        return self.credit_note_id._get_records_action(name=self.env._("Credit Note"))
