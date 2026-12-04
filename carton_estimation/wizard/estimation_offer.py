from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_amount


class CartonEstimationOfferWizard(models.TransientModel):
    """The price the customer asks for, after the estimation was sent"""
    _name = 'carton.estimation.offer.wizard'
    _description = "Customer's Offer"

    estimation_id = fields.Many2one('carton.estimation', required=True, ondelete='cascade')
    currency_id = fields.Many2one(related='estimation_id.offer_currency_id')
    company_currency_id = fields.Many2one(related='estimation_id.currency_id')
    our_price = fields.Monetary(string="Our Price (per carton)", compute='_compute_figures')
    unit_cost = fields.Monetary(string="Cost per Carton", compute='_compute_figures',
                                currency_field='company_currency_id')
    offer_price = fields.Monetary(string="Customer's Offer (per carton)", required=True)
    offer_date = fields.Date(string="Offer Date", required=True, default=fields.Date.context_today)
    note = fields.Char(string="Note", help="E.g. the customer's email: \"we can pay 0.80\"")
    offer_markup = fields.Float(string="Markup on Cost at the Offer (%)", digits=(16, 2), compute='_compute_figures')
    below_cost = fields.Boolean(compute='_compute_figures')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        estimation = self.env['carton.estimation'].browse(res.get('estimation_id'))
        if estimation.customer_offer_price:
            res.update({'offer_price': estimation.customer_offer_price,
                        'offer_date': estimation.customer_offer_date,
                        'note': estimation.customer_offer_note})
        return res

    @api.depends('estimation_id', 'offer_price')
    def _compute_figures(self):
        for wizard in self:
            estimation = wizard.estimation_id
            wizard.our_price = estimation._customer_price()[0] if estimation else 0.0
            wizard.unit_cost = estimation.unit_cost
            price = estimation._to_company_price(wizard.offer_price, wizard.currency_id) if estimation else 0.0
            wizard.offer_markup = 100 * (price / estimation.unit_cost - 1) if price and estimation.unit_cost else 0.0
            wizard.below_cost = bool(price and price < estimation.unit_cost)

    def action_apply(self):
        self.ensure_one()
        if self.offer_price <= 0:
            raise UserError(self.env._("Give the customer's price per carton."))
        estimation = self.estimation_id
        estimation.write({
            'customer_offer_price': self.offer_price,
            'customer_offer_date': self.offer_date,
            'customer_offer_note': self.note,
        })
        if estimation.lead_id:
            body = self.env._(
                "%(estimation)s: the customer offers %(offer)s per carton (our price %(ours)s, markup %(markup)s %%).",
                estimation=estimation.name, offer=format_amount(self.env, self.offer_price, self.currency_id),
                ours=format_amount(self.env, self.our_price, self.currency_id), markup='%.1f' % self.offer_markup)
            if self.note:
                body += ' ' + self.note
            estimation.lead_id.message_post(body=Markup('%s') % body)
        return {'type': 'ir.actions.act_window_close'}


class CartonEstimationQuoteWizard(models.TransientModel):
    """Which price the quotation takes: ours or the customer's offer"""
    _name = 'carton.estimation.quote.wizard'
    _description = "Create Quotation from an Estimation"

    estimation_id = fields.Many2one('carton.estimation', required=True, ondelete='cascade')
    currency_id = fields.Many2one(related='estimation_id.offer_currency_id')
    our_price = fields.Monetary(string="Our Price (per carton)", compute='_compute_prices')
    offer_price = fields.Monetary(related='estimation_id.customer_offer_price', currency_field='currency_id')
    offer_markup = fields.Float(related='estimation_id.offer_markup')
    margin_percent = fields.Float(related='estimation_id.margin_percent', string="Our Markup (%)")
    price_source = fields.Selection([
        ('ours', "Our price"),
        ('customer', "The customer's offer"),
    ], string="Price per Carton", required=True, default='customer')

    @api.depends('estimation_id')
    def _compute_prices(self):
        for wizard in self:
            wizard.our_price = wizard.estimation_id._customer_price()[0]

    def action_create(self):
        self.ensure_one()
        return self.estimation_id._create_quotation(self.price_source)
