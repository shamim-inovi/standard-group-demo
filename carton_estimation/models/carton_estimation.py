from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_amount, formatLang

# the wizard's inputs and results kept on a saved estimation (same names on both)
ESTIMATION_FIELDS = [
    'lead_id', 'order_id', 'company_id', 'sale_currency_id', 'length', 'width', 'height', 'ply_value_id',
    'liner_gsm_value_id', 'fluting_gsm_value_id', 'deckle_value_id', 'quantity', 'margin_percent', 'exchange_rate',
    'liner_price', 'fluting_price', 'deckle', 'cut_summary', 'blank_size', 'blank_area', 'board_area', 'board_gsm',
    'weight', 'total_weight', 'material_cost', 'conversion_cost', 'scrap_credit', 'unit_cost', 'unit_price', 'amount',
    'unit_price_sale', 'amount_sale', 'breakdown', 'deckle_comparison', 'variant_id',
]


class CartonEstimation(models.Model):
    """A carton estimation kept for the sales team (the Estimation's inputs and results); the
    customer gets only its summary (price, weight, drawing) by email from the lead"""
    _name = 'carton.estimation'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _description = "Carton Estimation"
    _order = 'id desc'

    name = fields.Char(string="Reference", required=True, readonly=True, copy=False, default='New')
    user_id = fields.Many2one('res.users', string="Estimated By", default=lambda self: self.env.user, readonly=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, readonly=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    sale_currency_id = fields.Many2one('res.currency', string="Sale Currency", readonly=True)
    foreign_currency = fields.Boolean(compute='_compute_foreign_currency')
    lead_id = fields.Many2one('crm.lead', string="Lead / Opportunity", index='btree_not_null', ondelete='set null')
    order_id = fields.Many2one('sale.order', string="Quotation", index='btree_not_null', ondelete='set null')
    partner_id = fields.Many2one('res.partner', string="Customer", compute='_compute_partner_id', store=True)
    variant_id = fields.Many2one('product.product', string="Carton Product", readonly=True)

    # inputs
    length = fields.Integer(string="Length (mm)", readonly=True)
    width = fields.Integer(string="Width (mm)", readonly=True)
    height = fields.Integer(string="Height (mm)", readonly=True)
    size = fields.Char(string="Size (mm)", compute='_compute_size', store=True)
    ply_value_id = fields.Many2one('product.attribute.value', string="Ply", readonly=True)
    liner_gsm_value_id = fields.Many2one('product.attribute.value', string="Liner GSM", readonly=True)
    fluting_gsm_value_id = fields.Many2one('product.attribute.value', string="Fluting GSM", readonly=True)
    deckle_value_id = fields.Many2one('product.attribute.value', string="Reel Width", readonly=True)
    quantity = fields.Float(string="Quantity", digits='Product Unit', readonly=True)
    margin_percent = fields.Float(string="Markup on Cost (%)", digits=(16, 2), readonly=True)
    exchange_rate = fields.Float(string="Exchange Rate", digits=(16, 4), readonly=True)
    liner_price = fields.Float(string="Liner Paper (per kg)", digits='Product Price', readonly=True)
    fluting_price = fields.Float(string="Fluting Paper (per kg)", digits='Product Price', readonly=True)

    # results
    deckle = fields.Char(string="Reel Width Used", readonly=True)
    cut_summary = fields.Char(string="Cut From", readonly=True)
    blank_size = fields.Char(string="Blank (mm)", readonly=True)
    blank_area = fields.Float(string="Blank Area (m²)", digits=(16, 4), readonly=True)
    board_area = fields.Float(string="Board Used (m²)", digits=(16, 4), readonly=True)
    board_gsm = fields.Float(string="Board (g/m²)", digits=(16, 1), readonly=True)
    weight = fields.Float(string="Carton Weight (kg)", digits=(16, 3), readonly=True)
    total_weight = fields.Float(string="Total Weight (kg)", digits=(16, 1), readonly=True)
    material_cost = fields.Monetary(string="Material Cost", readonly=True)
    conversion_cost = fields.Monetary(string="Conversion Cost", readonly=True)
    scrap_credit = fields.Monetary(string="Scrap Value", readonly=True)
    unit_cost = fields.Monetary(string="Cost per Carton", readonly=True)
    unit_price = fields.Monetary(string="Price per Carton", readonly=True)
    amount = fields.Monetary(string="Estimated Amount", readonly=True)
    unit_price_sale = fields.Monetary(string="Price per Carton ", currency_field='sale_currency_id', readonly=True)
    amount_sale = fields.Monetary(string="Estimated Amount ", currency_field='sale_currency_id', readonly=True)
    sales_price = fields.Float(string="Sales Price per Carton", min_display_digits='Product Price', readonly=True,
                               help="An existing carton offered at its Sales Price, a pricelist's or a margin's "
                                    "(in the sale currency), not estimated: 0 for an estimation")
    breakdown = fields.Html(sanitize=False, readonly=True)
    deckle_comparison = fields.Html(sanitize=False, readonly=True)
    drawing = fields.Image(string="Drawing", readonly=True, max_width=1024, max_height=1024)

    # the customer's counter-offers (after the estimation was sent), all kept; the latest one, in
    # the currency offered
    customer_offer_ids = fields.One2many('carton.estimation.offer', 'estimation_id', string="Customer's Offers",
                                         readonly=True)
    customer_offer_count = fields.Integer(compute='_compute_customer_offer_count')
    offer_currency_id = fields.Many2one('res.currency', compute='_compute_foreign_currency')
    customer_offer_price = fields.Monetary(string="Customer's Offer (per carton)", currency_field='offer_currency_id',
                                           compute='_compute_customer_offer', store=True)
    customer_offer_date = fields.Date(string="Offer Date", compute='_compute_customer_offer', store=True)
    customer_offer_note = fields.Char(string="Offer Note", compute='_compute_customer_offer', store=True)
    offer_markup = fields.Float(string="Markup on Cost at the Offer (%)", digits=(16, 2), compute='_compute_offer_markup',
                                help="The markup on cost the customer's price leaves: (price - cost) / cost")
    offer_margin = fields.Float(string="Margin on Price at the Offer (%)", digits=(16, 2), compute='_compute_offer_markup',
                                help="(price - cost) / price, as the sales order's Margin")
    price_margin = fields.Float(string="Margin on Price (%)", digits=(16, 2), compute='_compute_offer_markup',
                                help="Our price's margin: (price - cost) / price, as the sales order's Margin (the "
                                     "markup is on cost)")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('carton.estimation') or 'New'
        estimations = super().create(vals_list)
        estimations._move_lead_to_estimation_stage()
        estimations._update_lead_revenue()
        return estimations

    def write(self, vals):
        res = super().write(vals)
        if {'amount', 'lead_id'} & set(vals):
            self._update_lead_revenue()
        return res

    def _update_lead_revenue(self):
        """The lead's Expected Revenue: the estimated amount saved, until it has its quotation
        (then the quotation's)"""
        for estimation in self.filtered(lambda e: e.lead_id and e.amount and not e.order_id):
            lead = estimation.lead_id
            if lead.stage_id.is_won or not lead.active:
                continue
            lead.expected_revenue = estimation.currency_id._convert(
                estimation.amount, lead.company_currency or estimation.currency_id,
                lead.company_id or estimation.company_id, fields.Date.context_today(estimation))

    def _move_lead_to_estimation_stage(self):
        """The lead of a new estimation goes to the company's estimation stage (Sales settings),
        forward only: a lead already further (or won, or lost) stays"""
        for estimation in self.filtered('lead_id'):
            stage = estimation.company_id.carton_lead_stage_id
            lead = estimation.lead_id
            if not stage or not lead.active or lead.stage_id == stage or lead.stage_id.is_won:
                continue
            if lead.stage_id and lead.stage_id.sequence >= stage.sequence:
                continue
            lead.stage_id = stage

    @api.depends('company_id', 'sale_currency_id')
    def _compute_foreign_currency(self):
        for estimation in self:
            estimation.foreign_currency = (estimation.sale_currency_id
                                           and estimation.sale_currency_id != estimation.currency_id)
            estimation.offer_currency_id = (estimation.sale_currency_id if estimation.foreign_currency
                                            else estimation.currency_id)

    @api.depends('customer_offer_ids')
    def _compute_customer_offer_count(self):
        for estimation in self:
            estimation.customer_offer_count = len(estimation.customer_offer_ids)

    @api.depends('customer_offer_ids.price', 'customer_offer_ids.date', 'customer_offer_ids.note')
    def _compute_customer_offer(self):
        """The latest offer: by its date, then the last one recorded"""
        for estimation in self:
            latest = estimation._latest_customer_offer()
            estimation.customer_offer_price = latest.price
            estimation.customer_offer_date = latest.date
            estimation.customer_offer_note = latest.note

    def _latest_customer_offer(self):
        self.ensure_one()
        return self.customer_offer_ids.sorted(lambda offer: (offer.date, offer.id), reverse=True)[:1]

    @api.depends('customer_offer_price', 'unit_cost', 'unit_price', 'exchange_rate')
    def _compute_offer_markup(self):
        for estimation in self:
            estimation.offer_markup, estimation.offer_margin = estimation._offer_percents(
                estimation.customer_offer_price, estimation.offer_currency_id)
            estimation.price_margin = (100 * (estimation.unit_price - estimation.unit_cost) / estimation.unit_price
                                       if estimation.unit_price else 0.0)

    def _offer_percents(self, offer_price, currency):
        """(markup, margin) in % of a price per carton in `currency`: markup = profit / cost, margin =
        profit / price. 0 where there is nothing to divide by."""
        self.ensure_one()
        price = self._to_company_price(offer_price, currency)
        if not price:
            return 0.0, 0.0
        profit = price - self.unit_cost
        return 100 * profit / self.unit_cost if self.unit_cost else 0.0, 100 * profit / price

    def _to_company_price(self, amount, currency):
        """A price in `currency` in the company's: at the estimation's rate for its sale currency"""
        self.ensure_one()
        if not amount or currency == self.currency_id:
            return amount
        if currency == self.sale_currency_id and self.exchange_rate:
            return amount * self.exchange_rate
        return currency._convert(amount, self.currency_id, self.company_id, fields.Date.context_today(self))

    @api.depends('lead_id.partner_id', 'order_id.partner_id')
    def _compute_partner_id(self):
        for estimation in self:
            estimation.partner_id = estimation.order_id.partner_id or estimation.lead_id.partner_id

    @api.depends('length', 'width', 'height')
    def _compute_size(self):
        for estimation in self:
            estimation.size = '%s x %s x %s' % (estimation.length, estimation.width, estimation.height)

    # the customer's summary

    def _customer_price(self):
        """Price per carton and amount in the currency the customer is offered"""
        self.ensure_one()
        if self.sales_price:
            return self.sales_price, self.sales_price * self.quantity, self.sale_currency_id
        if self.foreign_currency:
            return self.unit_price_sale, self.amount_sale, self.sale_currency_id
        return self.unit_price, self.amount, self.currency_id

    def _price_text(self, price, currency):
        """A price per carton with all its decimals: USD 0.323 is not 0.32"""
        decimals = len(('%.6f' % price).rstrip('0').partition('.')[2])
        if decimals <= currency.decimal_places:
            return format_amount(self.env, price, currency)
        text = formatLang(self.env, price, digits=decimals)
        parts = (currency.symbol, text) if currency.position == 'before' else (text, currency.symbol)
        return '\N{NO-BREAK SPACE}'.join(parts)

    def _customer_description(self):
        self.ensure_one()
        return self.env._(
            "Corrugated carton (RSC), %(ply)s, %(size)s mm inside, kraft liner %(liner)s / fluting %(fluting)s GSM",
            ply=self.ply_value_id.name, size=self.size, liner=self.liner_gsm_value_id.name,
            fluting=self.fluting_gsm_value_id.name)

    def _customer_summary_html(self, image_url=False):
        """The email's body: price and weight only, never the cost or the markup"""
        self.ensure_one()
        price, amount, currency = self._customer_price()
        lead = self.lead_id
        return self.env['ir.qweb']._render('carton_estimation.carton_estimation_customer_summary', {
            'estimation': self,
            'customer_name': lead.contact_name or lead.partner_id.name or lead.partner_name,
            'description': self._customer_description(),
            'quantity': '{:,.0f}'.format(self.quantity),
            'price': self._price_text(price, currency) if self.sales_price else format_amount(self.env, price, currency),
            'amount': format_amount(self.env, amount, currency),
            'weight': '%.3f' % self.weight,
            'total_weight': '{:,.1f}'.format(self.total_weight),
            'image_url': image_url,
            'company': self.company_id,
            'user': self.env.user,
        })

    def action_send_to_customer(self):
        """The lead's email composer (a reply in its chatter), with the summary and the drawing"""
        self.ensure_one()
        lead = self.lead_id
        if not lead:
            raise UserError(self.env._("Open the Estimation from a lead to send it to the customer."))
        if not lead.partner_id:
            lead._handle_partner_assignment(create_missing=True)
        if not (lead.partner_id.email or lead.email_from):
            raise UserError(self.env._("The lead has no email address: add it first."))
        attachments = self.env['ir.attachment']
        image_url = False
        if self.drawing:
            attachments = self.env['ir.attachment'].create({
                'name': '%s %s.png' % (self.name.replace('/', '-'), self.size.replace(' ', '')),
                'raw': self.drawing.content,  # a BinaryValue
                'mimetype': 'image/png',
                'res_model': 'crm.lead',
                'res_id': lead.id,
            })
            # in the email body too: a link the customer's mail client can load
            image_url = '%s/web/image/%s?access_token=%s' % (
                lead.get_base_url(), attachments.id, attachments.generate_access_token()[0])
        composer = self.env['mail.compose.message'].with_context(
            default_model='crm.lead', default_res_ids=lead.ids, default_composition_mode='comment',
        ).create({
            'model': 'crm.lead',
            'res_ids': str(lead.ids),
            'composition_mode': 'comment',
            'message_type': 'comment',
            'subject': self.env._("Our offer for your carton: %(size)s mm, %(ply)s", size=self.size,
                                  ply=self.ply_value_id.name),
            'body': self._customer_summary_html(image_url),
            'partner_ids': [(6, 0, lead.partner_id.ids)],
            'attachment_ids': [(6, 0, attachments.ids)],
        })
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Send the Proposal") if self.sales_price else self.env._("Send the Estimation"),
            'res_model': 'mail.compose.message',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'res_id': composer.id,
            'target': 'new',
            # once sent from the lead (now or scheduled), logged here (crm.lead message_post)
            'context': {'carton_estimation_sent_id': self.id},
        }

    def _log_sent_email(self, message):
        """Keep the email sent from the lead in this estimation's chatter too: a note, so nobody is
        emailed again and the customer's reply (to the lead's message) goes to the lead"""
        self.ensure_one()
        recipients = ', '.join(message.partner_ids.mapped(lambda p: p.email_formatted or p.name))
        title = (self.env._("Proposal emailed to %s", recipients) if recipients and self.sales_price
                 else self.env._("Estimation emailed to %s", recipients) if recipients
                 else self.env._("Estimation emailed from the lead"))
        self.message_post(
            body=Markup('<p>%s</p>%s') % (title, message.body or ''),
            subject=message.subject,
            author_id=message.author_id.id,
            subtype_xmlid='mail.mt_note',
            attachment_ids=[attachment.copy({'res_model': self._name, 'res_id': self.id}).id
                            for attachment in message.sudo().attachment_ids],
        )

    # the quotation, from the saved estimation

    def _wizard(self):
        """An Estimation with this one's inputs, its paper prices and its rate (for the carton
        product and its BoM)"""
        self.ensure_one()
        vals = {
            'estimation_id': self.id,
            'company_id': self.company_id.id,
            'lead_id': self.lead_id.id,
            'length': self.length,
            'width': self.width,
            'height': self.height,
            'ply_value_id': self.ply_value_id.id,
            'liner_gsm_value_id': self.liner_gsm_value_id.id,
            'fluting_gsm_value_id': self.fluting_gsm_value_id.id,
            'deckle_value_id': self.deckle_value_id.id,
            'quantity': self.quantity,
            'margin_percent': 0.0 if self.sales_price else self.margin_percent,
            'liner_price': self.liner_price,
            'fluting_price': self.fluting_price,
        }
        if self.exchange_rate:
            vals['exchange_rate'] = self.exchange_rate
        return self.env['carton.estimation.wizard'].with_company(self.company_id).create(vals)

    def _fill_existing_cost(self):
        """The cost from the carton's BoM on the proposals at a sales price saved without it (before
        20.0.1.21.0); their price stays"""
        for estimation in self:
            wizard = estimation._wizard()
            if wizard.variant_id:
                estimation.write(wizard._existing_cost_values(estimation.unit_price))

    def _quotation_price(self, currency, source='ours'):
        """The price per carton in the quotation's currency: ours (saved) or the customer's offer
        (`source` 'customer'), at the estimation's rate for its sale currency"""
        self.ensure_one()
        if source == 'customer':
            if currency == self.offer_currency_id:
                return self.customer_offer_price
            price = self._to_company_price(self.customer_offer_price, self.offer_currency_id)
        else:
            if self.sales_price and currency == self.sale_currency_id:
                return self.sales_price
            if currency == self.sale_currency_id and self.unit_price_sale:
                return self.unit_price_sale
            price = self.unit_price
        if currency == self.currency_id:
            return price
        if currency == self.sale_currency_id and self.exchange_rate:
            return price / self.exchange_rate
        return self.currency_id._convert(price, currency, self.company_id, fields.Date.context_today(self))

    def action_insert_product(self):
        """The carton of this estimation in the products: its variant, with its BoM and price,
        created when new (as the Estimation's Insert into Product)"""
        self.ensure_one()
        variant, created = self._wizard()._ensure_product()
        self.variant_id = variant
        message = (self.env._("Carton created, with its BoM: %s", variant.display_name) if created
                   else self.env._("The carton exists already: %s", variant.display_name))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'type': 'success', 'message': message, 'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'}},
        }

    def action_customer_offer(self):
        """Record the price the customer asks for (a counter-offer to the estimation sent)"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Customer's Offer"),
            'res_model': 'carton.estimation.offer.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_estimation_id': self.id},
        }

    def action_view_customer_offers(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Customer's Offers: %s", self.name),
            'res_model': 'carton.estimation.offer',
            'view_mode': 'list',
            'domain': [('estimation_id', '=', self.id)],
        }

    def action_create_quotation(self):
        """The lead's quotation with the carton: with a customer's offer, choose its price or ours
        first"""
        self.ensure_one()
        self._check_quotation()
        if self.customer_offer_price:
            return {
                'type': 'ir.actions.act_window',
                'name': self.env._("Create Quotation"),
                'res_model': 'carton.estimation.quote.wizard',
                'view_mode': 'form',
                'target': 'new',
                'context': {'default_estimation_id': self.id},
            }
        return self._create_quotation()

    def _check_quotation(self):
        if self.order_id:
            raise UserError(self.env._("This estimation has its quotation already: %s.", self.order_id.name))
        if not self.lead_id:
            raise UserError(self.env._("This estimation has no lead: open the quotation's Estimation instead."))

    def _create_quotation(self, source='ours'):
        """The lead's quotation with the carton at our price or the customer's offer (the carton,
        with its BoM, created when new); the lead's Expected Revenue, when not set, the amount"""
        self.ensure_one()
        self._check_quotation()
        lead = self.lead_id
        if not lead.partner_id:
            lead._handle_partner_assignment(create_missing=True)
        if not lead.partner_id:
            raise UserError(self.env._("Set the lead's customer (or its contact name / company) first."))
        wizard = self._wizard()
        if self.sales_price and wizard.variant_id:
            variant = wizard._existing_product()
        else:
            variant, _created = wizard._ensure_product()
        order = self.env['sale.order'].with_context(lead._prepare_opportunity_quotation_context()).create({})
        line = self.env['sale.order.line'].create({
            'order_id': order.id,
            'product_id': variant.id,
            'product_uom_qty': self.quantity,
        })
        line.price_unit = self._quotation_price(order.currency_id, source)
        if self.sales_price:
            line.discount = 0.0  # the price sent, not less the customer's pricelist discount
        self.write({'order_id': order.id, 'variant_id': variant.id})
        order.message_post(body=self.env._("Created from the carton estimation %s.", self.name) if source != 'customer'
                           else self.env._("Created from the carton estimation %s, at the customer's offer.", self.name))
        if line.price_unit:
            # the quotation's amount (our price or the customer's offer)
            amount = self._to_company_price(line.price_unit, order.currency_id) * self.quantity
            lead.expected_revenue = self.currency_id._convert(
                amount, lead.company_currency or self.currency_id, lead.company_id or self.company_id,
                fields.Date.context_today(self))
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'sale.order',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'res_id': order.id,
            'target': 'current',
        }

    def action_open_lead(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'crm.lead', 'res_id': self.lead_id.id,
                'view_mode': 'form', 'views': [(False, 'form')]}
