from odoo import api, fields, models
from odoo.exceptions import UserError


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    claim_tolerance = fields.Float(
        string='Claim Tolerance (%)', compute='_compute_claim_tolerance', store=True, readonly=False,
        help="A shortage up to this % of the expected quantity is not claimed from the supplier")
    claim_ids = fields.One2many('purchase.supplier.claim', 'purchase_id', string='Claims')
    claim_count = fields.Integer(compute='_compute_claim_count')
    claim_goods_received = fields.Boolean(
        string='Goods Received', compute='_compute_claim_goods_received',
        help="Some of the order's goods reached the company (at the port, the gate or the warehouse): a claim "
             "can be made from then on")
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

    def _claim_received_moves(self):
        """The order's goods that reached the company: a done move of its receipt chain into an
        internal location (an import's port yard or customs, the gate into WH/Input, a local
        receipt, the stock), not the shipment on board (into a transit location)"""
        self.ensure_one()
        moves = self.sudo().order_line.move_ids
        chain = self.env['stock.move'].sudo()
        while moves:
            chain |= moves
            moves = moves.move_dest_ids - chain
        return chain.filtered(lambda m: m.state == 'done' and m.location_dest_id.usage == 'internal')

    @api.depends('order_line.move_ids.state', 'order_line.move_ids.move_dest_ids.state')
    def _compute_claim_goods_received(self):
        for order in self:
            order.claim_goods_received = order.state == 'purchase' and bool(order._claim_received_moves())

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
        if not self.claim_goods_received:
            raise UserError(self.env._(
                "%s: a claim is made once the goods are received (at the port, the gate or the warehouse).",
                self.name))
        claim = self.env['purchase.supplier.claim'].create({'purchase_id': self.id, 'claim_type': 'damage'})
        return claim._open()
