from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    claim_tolerance = fields.Float(
        string='Claim Tolerance (%)', company_dependent=True,
        help="A shortage up to this % of the expected quantity is not claimed (empty: the company's "
             "default). Copied to the purchase orders.")
    claim_count = fields.Integer(string='Claims', compute='_compute_claim_stats')
    claim_pct = fields.Float(
        string='Claims (% of purchases)', compute='_compute_claim_stats',
        help="Claimed amount (net of tolerance, cancelled claims aside) against the confirmed purchases, "
             "in the company's currency: a supplier scorecard figure")

    @api.depends_context('company')
    def _compute_claim_stats(self):
        Claim = self.env['purchase.supplier.claim'].sudo()
        Order = self.env['purchase.order'].sudo()
        company = self.env.company
        for partner in self:
            commercial = partner.commercial_partner_id
            if not commercial.id:
                partner.claim_count = partner.claim_pct = 0
                continue
            claims = Claim.search([('partner_id', 'child_of', commercial.id), ('state', '!=', 'cancelled')])
            partner.claim_count = len(claims)
            orders = Order.search([('partner_id', 'child_of', commercial.id), ('state', '=', 'purchase'),
                                   ('company_id', '=', company.id)])
            purchased = sum(o.currency_id._convert(o.amount_untaxed, company.currency_id, company, o.date_order or
                                                   fields.Date.today()) for o in orders)
            claimed = sum(c.currency_id._convert(c.amount_claimable, company.currency_id, company, c.date)
                          for c in claims.filtered(lambda c: c.company_id == company))
            partner.claim_pct = 100 * claimed / purchased if purchased else 0

    def action_view_claims(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('standardmh_purchase_claim.action_supplier_claim')
        action['domain'] = [('partner_id', 'child_of', self.commercial_partner_id.id)]
        action['context'] = {}
        return action
