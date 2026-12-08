from odoo import api, fields, models


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    claim_tolerance = fields.Float(
        string='Claim Tolerance (%)', compute='_compute_claim_tolerance', store=True, readonly=False,
        help="A shortage up to this % of the expected quantity is not claimed from the supplier")
    claim_ids = fields.One2many('purchase.supplier.claim', 'purchase_id', string='Claims')
    claim_count = fields.Integer(compute='_compute_claim_count')
    claim_origin_id = fields.Many2one('purchase.supplier.claim', string='Replacement of Claim', readonly=True,
                                      copy=False, index='btree_not_null')

    @api.depends('partner_id', 'company_id')
    def _compute_claim_tolerance(self):
        for order in self:
            company = order.company_id or self.env.company
            partner = order.partner_id.commercial_partner_id.with_company(company)
            order.claim_tolerance = partner.claim_tolerance or company.claim_tolerance

    @api.depends('claim_ids')
    def _compute_claim_count(self):
        for order in self:
            order.claim_count = len(order.claim_ids)

    def action_view_claims(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('standardmh_purchase_claim.action_supplier_claim')
        action['domain'] = [('purchase_id', '=', self.id)]
        action['context'] = {'default_purchase_id': self.id}
        if len(self.claim_ids) == 1:
            action.update(view_mode='form', views=[(False, 'form')], res_id=self.claim_ids.id)
        return action

    def action_create_claim(self):
        """A claim by hand: its lines entered on the claim"""
        self.ensure_one()
        claim = self.env['purchase.supplier.claim'].create({'purchase_id': self.id, 'claim_type': 'damage'})
        return claim._open()
