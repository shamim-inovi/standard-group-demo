from odoo import api, fields, models


class PurchaseOrder(models.Model):
    """The accepted price against the Comparative Statement: the order's landed cost (normalised,
    company currency) against the lowest offer (L1) of the CS it was compared in, kept when the
    order is confirmed (stored: the dashboard groups and averages it per vendor)"""
    _inherit = 'purchase.order'

    sg_cs_ids = fields.Many2many(
        'supplies.cs', 'supplies_cs_purchase_order_rel', 'order_id', 'cs_id', string="Comparative Statements",
        readonly=True)
    sg_cs_id = fields.Many2one(
        'supplies.cs', string="Compared In (CS)", compute='_compute_sg_price_vs_cs', store=True,
        help="The approved CS with this order (the latest version), else the latest one")
    sg_landed_amount = fields.Monetary(
        string="Accepted Landed Cost", compute='_compute_sg_price_vs_cs', store=True,
        currency_field='company_currency_id')
    sg_cs_l1_amount = fields.Monetary(
        string="CS Lowest Offer (L1)", compute='_compute_sg_price_vs_cs', store=True,
        currency_field='company_currency_id')
    sg_price_vs_l1_pct = fields.Float(
        string="Price vs CS L1 (%)", compute='_compute_sg_price_vs_cs', store=True, aggregator='avg',
        digits=(16, 2), help="How much the accepted landed cost is above the CS's lowest offer, in %")
    sg_is_l1 = fields.Integer(
        string="Went to L1", compute='_compute_sg_price_vs_cs', store=True,
        help="1 when the accepted order is the CS's lowest offer")

    @api.depends('state', 'amount_total', 'sg_cs_ids.state', 'sg_cs_ids.version')
    def _compute_sg_price_vs_cs(self):
        for order in self:
            css = order.sg_cs_ids.sorted('version', reverse=True)
            cs = css.filtered(lambda c: c.state == 'approved')[:1] or css[:1]
            if order.state not in ('purchase', 'done') or not cs:
                order.sg_cs_id = cs
                order.sg_landed_amount = order.sg_cs_l1_amount = order.sg_price_vs_l1_pct = 0
                order.sg_is_l1 = 0
                continue
            landed = order.amount_landed_cc
            offers = [amount for amount in (cs.order_ids | order).mapped('amount_landed_cc') if amount > 0]
            l1 = min(offers) if offers else 0.0
            order.sg_cs_id = cs
            order.sg_landed_amount = landed
            order.sg_cs_l1_amount = l1
            order.sg_price_vs_l1_pct = round(100 * (landed - l1) / l1, 2) if l1 else 0.0
            order.sg_is_l1 = int(bool(l1) and abs(landed - l1) < 0.01)
