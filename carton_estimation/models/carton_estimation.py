from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_amount

# the wizard's inputs and results kept on a saved estimation (same names on both)
ESTIMATION_FIELDS = [
    'lead_id', 'order_id', 'company_id', 'sale_currency_id', 'length', 'width', 'height', 'ply_value_id',
    'liner_gsm_value_id', 'fluting_gsm_value_id', 'deckle_value_id', 'quantity', 'margin_percent', 'exchange_rate',
    'liner_price', 'fluting_price', 'deckle', 'cut_summary', 'blank_size', 'blank_area', 'board_area', 'board_gsm',
    'weight', 'total_weight', 'material_cost', 'scrap_credit', 'unit_cost', 'unit_price', 'amount',
    'unit_price_sale', 'amount_sale', 'breakdown', 'deckle_comparison', 'variant_id',
]


class CartonEstimation(models.Model):
    """A carton estimation kept for the sales team (the Estimation's inputs and results); the
    customer gets only its summary (price, weight, drawing) by email from the lead"""
    _name = 'carton.estimation'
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
    scrap_credit = fields.Monetary(string="Scrap Value", readonly=True)
    unit_cost = fields.Monetary(string="Cost per Carton", readonly=True)
    unit_price = fields.Monetary(string="Price per Carton", readonly=True)
    amount = fields.Monetary(string="Estimated Amount", readonly=True)
    unit_price_sale = fields.Monetary(string="Price per Carton ", currency_field='sale_currency_id', readonly=True)
    amount_sale = fields.Monetary(string="Estimated Amount ", currency_field='sale_currency_id', readonly=True)
    breakdown = fields.Html(sanitize=False, readonly=True)
    deckle_comparison = fields.Html(sanitize=False, readonly=True)
    drawing = fields.Image(string="Drawing", readonly=True, max_width=1024, max_height=1024)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('carton.estimation') or 'New'
        return super().create(vals_list)

    @api.depends('company_id', 'sale_currency_id')
    def _compute_foreign_currency(self):
        for estimation in self:
            estimation.foreign_currency = (estimation.sale_currency_id
                                           and estimation.sale_currency_id != estimation.currency_id)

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
        if self.foreign_currency:
            return self.unit_price_sale, self.amount_sale, self.sale_currency_id
        return self.unit_price, self.amount, self.currency_id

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
            'price': format_amount(self.env, price, currency),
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
            'name': self.env._("Send the Estimation"),
            'res_model': 'mail.compose.message',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'res_id': composer.id,
            'target': 'new',
        }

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
            'margin_percent': self.margin_percent,
            'liner_price': self.liner_price,
            'fluting_price': self.fluting_price,
        }
        if self.exchange_rate:
            vals['exchange_rate'] = self.exchange_rate
        return self.env['carton.estimation.wizard'].with_company(self.company_id).create(vals)

    def _quotation_price(self, currency):
        """The saved price per carton in the quotation's currency: the estimate's rate for its
        sale currency"""
        self.ensure_one()
        if currency == self.currency_id:
            return self.unit_price
        if currency == self.sale_currency_id and self.unit_price_sale:
            return self.unit_price_sale
        if currency == self.sale_currency_id and self.exchange_rate:
            return self.unit_price / self.exchange_rate
        return self.currency_id._convert(self.unit_price, currency, self.company_id, fields.Date.context_today(self))

    def action_create_quotation(self):
        """The lead's quotation with the carton at this estimation's price (the carton, with its
        BoM, created when new); the lead's Expected Revenue, when not set, the estimated amount"""
        self.ensure_one()
        if self.order_id:
            raise UserError(self.env._("This estimation has its quotation already: %s.", self.order_id.name))
        lead = self.lead_id
        if not lead:
            raise UserError(self.env._("This estimation has no lead: open the quotation's Estimation instead."))
        if not lead.partner_id:
            lead._handle_partner_assignment(create_missing=True)
        if not lead.partner_id:
            raise UserError(self.env._("Set the lead's customer (or its contact name / company) first."))
        variant, _created = self._wizard()._ensure_product()
        order = self.env['sale.order'].with_context(lead._prepare_opportunity_quotation_context()).create({})
        line = self.env['sale.order.line'].create({
            'order_id': order.id,
            'product_id': variant.id,
            'product_uom_qty': self.quantity,
        })
        line.price_unit = self._quotation_price(order.currency_id)
        self.write({'order_id': order.id, 'variant_id': variant.id})
        order.message_post(body=self.env._("Created from the carton estimation %s.", self.name))
        if not lead.expected_revenue:
            lead.expected_revenue = self.currency_id._convert(
                self.amount, lead.company_currency or self.currency_id, lead.company_id or self.company_id,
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
