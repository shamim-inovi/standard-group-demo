from odoo import api, fields, models


class CartonEstimationOffer(models.Model):
    """A price the customer offered for an estimation: every offer is kept, the latest one is the
    estimation's Customer's Offer"""
    _name = 'carton.estimation.offer'
    _description = "Customer's Offer on a Carton Estimation"
    _order = 'date desc, id desc'

    estimation_id = fields.Many2one('carton.estimation', string="Estimation", required=True, readonly=True,
                                    index=True, ondelete='cascade')
    currency_id = fields.Many2one('res.currency', required=True, readonly=True)
    price = fields.Monetary(string="Customer's Offer (per carton)", required=True, readonly=True)
    date = fields.Date(string="Offer Date", required=True, readonly=True, default=fields.Date.context_today)
    user_id = fields.Many2one('res.users', string="Recorded By", readonly=True, default=lambda self: self.env.user)
    note = fields.Char(string="Offer Note", readonly=True)
    unit_cost = fields.Monetary(related='estimation_id.unit_cost', currency_field='company_currency_id')
    company_currency_id = fields.Many2one(related='estimation_id.currency_id', string="Company Currency")
    markup = fields.Float(string="Markup on Cost (%)", digits=(16, 2), compute='_compute_percents',
                          help="Profit / cost: (price - cost) / cost")
    margin = fields.Float(string="Margin on Price (%)", digits=(16, 2), compute='_compute_percents',
                          help="Profit / selling price: (price - cost) / price")

    @api.depends('price', 'currency_id', 'estimation_id.unit_cost', 'estimation_id.exchange_rate')
    def _compute_percents(self):
        for offer in self:
            offer.markup, offer.margin = offer.estimation_id._offer_percents(offer.price, offer.currency_id)
