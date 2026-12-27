import re

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tools import float_round, format_amount

from ..models import carton_drawing, carton_formula
from ..models.carton_estimation import ESTIMATION_FIELDS

SIZE_RE = re.compile(r'(\d+)\s*[xX×*]\s*(\d+)\s*[xX×*]\s*(\d+)')
GRADE_RE = re.compile(r'L\s*(\d+)\s*/\s*F\s*(\d+)', re.I)
NUMBER_RE = re.compile(r'(\d+)')


def _number(value):
    match = NUMBER_RE.search(value.name or '')
    return int(match.group(1)) if match else 0


class CartonEstimationWizard(models.TransientModel):
    """Estimate a carton from its size, ply and paper (the BoM formula of the demo cartons), then
    put it on the carton product (a variant and its BoM) and on the quotation."""
    _name = 'carton.estimation.wizard'
    _description = "Carton Estimation"

    order_id = fields.Many2one('sale.order', string="Quotation")
    lead_id = fields.Many2one('crm.lead', string="Lead / Opportunity")
    estimation_id = fields.Many2one('carton.estimation', string="Saved Estimation", readonly=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    # the currency the carton is sold in (the quotation's, else the carton pricelist's: USD for
    # deemed export) and its rate, in company currency per unit: Odoo's (Accounting > Currencies)
    # by default, editable for this estimate
    sale_currency_id = fields.Many2one('res.currency', string="Sale Currency", compute='_compute_sale_currency')
    foreign_currency = fields.Boolean(compute='_compute_sale_currency')
    exchange_rate = fields.Float(string="Exchange Rate", compute='_compute_exchange_rate', store=True,
                                 readonly=False, digits=(16, 4),
                                 help="Company currency per unit of the sale currency (e.g. BDT per USD): "
                                      "Odoo's latest rate (Accounting > Configuration > Currencies) by default. "
                                      "Change it for this estimate: the vendor prices in that currency and the "
                                      "price in it follow.")
    rate_note = fields.Char(compute='_compute_exchange_rate', store=True)
    rate_unit = fields.Char(compute='_compute_sale_currency')
    length = fields.Integer(string="Length (mm)", required=True)
    width = fields.Integer(string="Width (mm)", required=True)
    height = fields.Integer(string="Height (mm)", required=True)
    ply_attribute_id = fields.Many2one(related='company_id.carton_ply_attribute_id')
    gsm_attribute_id = fields.Many2one(related='company_id.carton_gsm_attribute_id')
    ply_value_id = fields.Many2one('product.attribute.value', string="Ply", required=True,
                                   domain="[('attribute_id', '=', ply_attribute_id)]")
    liner_gsm_ids = fields.Many2many('product.attribute.value', compute='_compute_gsm_ids')
    fluting_gsm_ids = fields.Many2many('product.attribute.value', compute='_compute_gsm_ids')
    liner_gsm_value_id = fields.Many2one('product.attribute.value', string="Liner GSM", required=True,
                                         domain="[('id', 'in', liner_gsm_ids)]")
    fluting_gsm_value_id = fields.Many2one('product.attribute.value', string="Fluting GSM", required=True,
                                           domain="[('id', 'in', fluting_gsm_ids)]")
    deckle_ids = fields.Many2many('product.attribute.value', compute='_compute_deckle_ids',
                                  help="The reel widths the blank fits in, with reels of both papers")
    suggested_deckle_id = fields.Many2one('product.attribute.value', string="Suggested Reel Width",
                                          compute='_compute_deckle_ids',
                                          help="The reel width with the least edge trim: the least scrap")
    deckle_value_id = fields.Many2one('product.attribute.value', string="Reel Width",
                                      compute='_compute_deckle_value_id', store=True, readonly=False,
                                      domain="[('id', 'in', deckle_ids)]",
                                      help="Default: the suggested one, the least scrap. Another width when that "
                                           "reel is short, for instance.")
    quantity = fields.Float(string="Quantity", default=1000, required=True, digits='Product Unit')
    margin_percent = fields.Float(string="Markup on Cost (%)", digits=(16, 2),
                                  help="Added on the cost per carton: price = cost x (1 + markup). A 50 % markup "
                                       "is 33.3 % of the price.",
                                  default=lambda self: self.env.company.carton_margin)
    price_margin = fields.Float(string="Margin on Price (%)", compute='_compute_price_margin', digits=(16, 2),
                                help="The same as a share of the price: (price - cost) / price")

    # the reels, their cost per kg (editable) and the other materials' cost
    liner_reel_id = fields.Many2one('product.product', compute='_compute_estimate')
    fluting_reel_id = fields.Many2one('product.product', compute='_compute_estimate')
    liner_price = fields.Float(string="Liner Paper (per kg)", compute='_compute_paper_prices', store=True,
                               readonly=False, digits='Product Price')
    fluting_price = fields.Float(string="Fluting Paper (per kg)", compute='_compute_paper_prices', store=True,
                                 readonly=False, digits='Product Price')

    # the result
    error = fields.Char(compute='_compute_estimate')
    deckle = fields.Char(string="Reel Width Used", compute='_compute_estimate')
    cut_summary = fields.Char(string="Cut From", compute='_compute_estimate',
                              help="The reel width, the blanks across it and the edge trim")
    ups = fields.Integer(string="Blanks Across", compute='_compute_estimate')
    trim_percent = fields.Float(string="Edge Trim (%)", compute='_compute_estimate', digits=(16, 1))
    blank_size = fields.Char(string="Blank (mm)", compute='_compute_estimate')
    blank_area = fields.Float(string="Blank Area (m²)", compute='_compute_estimate', digits=(16, 4))
    board_area = fields.Float(string="Board Used (m²)", compute='_compute_estimate', digits=(16, 4),
                              help="Per carton, the edge trim included")
    board_gsm = fields.Float(string="Board (g/m²)", compute='_compute_estimate', digits=(16, 1))
    weight = fields.Float(string="Carton Weight (kg)", compute='_compute_estimate', digits=(16, 3))
    total_weight = fields.Float(string="Total Weight (kg)", compute='_compute_estimate', digits=(16, 1))
    material_cost = fields.Monetary(string="Material Cost", compute='_compute_estimate', currency_field='currency_id',
                                    help="Per carton")
    conversion_cost = fields.Monetary(string="Conversion Cost", compute='_compute_estimate', currency_field='currency_id',
                                      help="Per carton: the machines and labour of the carton's operations")
    scrap_credit = fields.Monetary(string="Scrap Value", compute='_compute_estimate', currency_field='currency_id',
                                   help="Per carton: the trim and slots sold as scrap")
    unit_cost = fields.Monetary(string="Cost per Carton", compute='_compute_estimate', currency_field='currency_id')
    unit_price = fields.Monetary(string="Price per Carton", compute='_compute_estimate', currency_field='currency_id')
    amount = fields.Monetary(string="Estimated Amount", compute='_compute_estimate', currency_field='currency_id')
    unit_price_sale = fields.Monetary(string="Price per Carton ", compute='_compute_estimate',
                                      currency_field='sale_currency_id', help="In the sale currency, at the rate")
    amount_sale = fields.Monetary(string="Estimated Amount ", compute='_compute_estimate',
                                  currency_field='sale_currency_id', help="In the sale currency, at the rate")
    breakdown = fields.Html(compute='_compute_estimate', sanitize=False)
    drawing = fields.Html(string="Drawing", compute='_compute_drawing', sanitize=False,
                          help="The carton and its blank, to scale")
    deckle_comparison = fields.Html(compute='_compute_estimate', sanitize=False)
    deckle_note = fields.Char(compute='_compute_estimate')
    stock_warning = fields.Html(compute='_compute_estimate', sanitize=False,
                                help="The materials this quantity needs that the free stock does not cover")

    # the carton product of this size, ply and paper, when there is one: with a price it is offered at
    # it, not estimated again (`use_existing`). The salesperson chooses where the price comes from
    # (`existing_basis`), for this offer only: the product's Sales Price and the pricelists stay
    variant_id = fields.Many2one('product.product', string="Existing Carton", compute='_compute_variant_id',
                                 help="The carton variant of this ply, size and paper, when it exists already")
    existing_currency_id = fields.Many2one('res.currency', compute='_compute_existing')
    existing_foreign = fields.Boolean(compute='_compute_existing')
    existing_sales_price = fields.Float(string="Product's Sales Price", compute='_compute_existing',
                                        min_display_digits='Product Price',
                                        help="The Sales Price on the carton product: this offer never changes it")
    has_existing_price = fields.Boolean(compute='_compute_existing')
    existing_cost = fields.Monetary(string="Cost per Carton", compute='_compute_existing', currency_field='currency_id',
                                    help="Computed now from the carton's bill of materials, as Compute Price from BoM. "
                                         "It becomes the product's Cost with the quotation or the proposal.")
    existing_basis = fields.Selection([
        ('sales_price', "Sales Price"),
        ('pricelist', "Pricelist"),
        ('margin', "Margin"),
    ], string="Price From", compute='_compute_existing_basis', store=True, readonly=False,
        help="Sales Price: the product's own.\nPricelist: the price of the pricelist chosen, for this quantity, its "
             "discount included.\nMargin: from the cost and the margin given, price = cost / (1 - margin).\n"
             "For this offer only.")
    existing_pricelist_id = fields.Many2one('product.pricelist', string="Pricelist",
                                            compute='_compute_existing_pricelist_id', store=True, readonly=False,
                                            domain="[('company_id', 'in', (False, company_id))]",
                                            help="The customer's by default")
    existing_margin = fields.Float(string="Margin (%)", compute='_compute_existing_margin', store=True, readonly=False,
                                   digits=(16, 2),
                                   help="The share of the price that is not cost: (price - cost) / price")
    existing_price = fields.Float(string="Price per Carton", compute='_compute_existing_price',
                                  min_display_digits='Product Price', help="What the customer is offered")
    existing_price_company = fields.Monetary(string="Price per Carton  ", compute='_compute_existing_price',
                                             currency_field='currency_id', help="In the company's currency, at the rate")
    existing_amount = fields.Monetary(string="Amount", compute='_compute_existing_price',
                                      currency_field='existing_currency_id')
    existing_below_cost = fields.Boolean(compute='_compute_existing_price')
    estimate_anyway = fields.Boolean(string="Estimate it anyway",
                                     help="Work out the cost and price of this carton again, e.g. at new paper prices")
    use_existing = fields.Boolean(compute='_compute_use_existing')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        company = self.env.company
        if not (company.carton_tmpl_id and company.carton_reel_tmpl_id and company.carton_ply_attribute_id
                and company.carton_size_attribute_id and company.carton_grade_attribute_id
                and company.carton_gsm_attribute_id and company.carton_deckle_attribute_id):
            raise UserError(self.env._("Set up the Carton Estimation first: Sales > Configuration > Settings."))
        return res

    @api.constrains('length', 'width', 'height', 'quantity', 'margin_percent')
    def _check_inputs(self):
        for wizard in self:
            if min(wizard.length, wizard.width, wizard.height) <= 0:
                raise ValidationError(self.env._("Give the length, width and height in mm."))
            if wizard.quantity <= 0:
                raise ValidationError(self.env._("Give the quantity."))
            if wizard.margin_percent < 0:
                raise ValidationError(self.env._("The margin cannot be negative."))

    # the reels in stock: paper type x GSM x reel width
    def _deckles(self):
        """[(reel width value, mm)]: the widths with a reel of the liner and of the fluting chosen"""
        company = self.company_id
        values = company.carton_reel_tmpl_id.attribute_line_ids.filtered(
            lambda l: l.attribute_id == company.carton_deckle_attribute_id).value_ids
        if self.liner_gsm_value_id and self.fluting_gsm_value_id:
            values = values.filtered(lambda d: all(
                self._reel(paper, gsm, d) for paper, gsm in (
                    (company.carton_liner_value_id, self.liner_gsm_value_id),
                    (company.carton_fluting_value_id, self.fluting_gsm_value_id))))
        return [(value, carton_formula.deckle_width(value.name)) for value in values]

    def _deckle_options(self):
        if not (self.width > 0 and self.height > 0):
            return []
        return carton_formula.deckle_options(self.width + self.height, self._deckles())

    @api.depends('width', 'height', 'liner_gsm_value_id', 'fluting_gsm_value_id')
    def _compute_deckle_ids(self):
        for wizard in self:
            options = wizard._deckle_options()
            wizard.deckle_ids = self.env['product.attribute.value'].browse([o[0].id for o in options])
            wizard.suggested_deckle_id = options[0][0] if options else False

    @api.depends('width', 'height', 'liner_gsm_value_id', 'fluting_gsm_value_id')
    def _compute_deckle_value_id(self):
        """The suggested width, again when the blank or the papers change"""
        for wizard in self:
            options = wizard._deckle_options()
            wizard.deckle_value_id = options[0][0] if options else False

    @api.depends('company_id')
    def _compute_gsm_ids(self):
        """The GSM of the reels there are, by paper type: e.g. liner 150/200, fluting 100/120"""
        for wizard in self:
            company = wizard.company_id
            values = company.carton_reel_tmpl_id.product_variant_ids.product_template_attribute_value_ids.product_attribute_value_id
            gsm = values.filtered(lambda v: v.attribute_id == company.carton_gsm_attribute_id)
            for paper, fname in ((company.carton_liner_value_id, 'liner_gsm_ids'),
                                 (company.carton_fluting_value_id, 'fluting_gsm_ids')):
                wizard[fname] = gsm.filtered(lambda v: company.carton_reel_tmpl_id.product_variant_ids.filtered(
                    lambda p: {paper, v} <= set(p.product_template_attribute_value_ids.product_attribute_value_id)))

    @api.depends('order_id', 'lead_id', 'company_id')
    def _compute_sale_currency(self):
        for wizard in self:
            company = wizard.company_id
            wizard.sale_currency_id = (wizard.order_id.currency_id or company.carton_pricelist_id.currency_id
                                       or company.currency_id)
            wizard.foreign_currency = wizard.sale_currency_id != company.currency_id
            wizard.rate_unit = '%s per %s' % (company.currency_id.name, wizard.sale_currency_id.name)

    @api.depends('order_id', 'lead_id', 'company_id')
    def _compute_exchange_rate(self):
        today = fields.Date.context_today(self)
        for wizard in self:
            company, currency = wizard.company_id, wizard.sale_currency_id
            if currency == company.currency_id:
                wizard.exchange_rate, wizard.rate_note = 1.0, False
                continue
            Rate = self.env['res.currency.rate'].sudo()
            domain = [('name', '<=', today), ('company_id', 'in', (company.id, False))]
            latest = [Rate.search(domain + [('currency_id', '=', c.id)], order='name desc', limit=1)
                      for c in (currency, company.currency_id)]
            # a currency without a rate is the reference one (rate 1): the company's, usually
            if not latest[0] and not latest[1]:
                wizard.exchange_rate = 0.0
                wizard.rate_note = self.env._(
                    "No %(currency)s rate in Odoo: give the rate (%(company)s per %(currency)s), or add it in "
                    "Accounting > Configuration > Currencies.", currency=currency.name,
                    company=company.currency_id.name)
                continue
            wizard.exchange_rate = currency._get_conversion_rate(currency, company.currency_id, company, today)
            date = max(r.name for r in latest if r)
            wizard.rate_note = (
                self.env._("Odoo's rate of today") if date == today else
                self.env._("Odoo's latest rate, of %(date)s (none today): change it if needed",
                           date=fields.Date.to_string(date)))

    def _to_company(self, amount, currency):
        """An amount in `currency` in the company's: at the estimate's rate for the sale currency"""
        company = self.company_id
        if currency == company.currency_id:
            return amount
        if currency == self.sale_currency_id and self.exchange_rate:
            return amount * self.exchange_rate
        return currency._convert(amount, company.currency_id, company, fields.Date.context_today(self))

    def _from_company(self, amount, currency):
        """An amount of the company's currency in `currency`: at the estimate's rate for the sale
        currency"""
        company = self.company_id
        if currency == company.currency_id:
            return amount
        if currency == self.sale_currency_id:
            if not self.exchange_rate:
                raise UserError(self.env._("Give the exchange rate (%(company)s per %(currency)s).",
                                           company=company.currency_id.name, currency=currency.name))
            return amount / self.exchange_rate
        return company.currency_id._convert(amount, currency, company, fields.Date.context_today(self))

    @api.depends('length', 'width', 'height', 'ply_value_id', 'liner_gsm_value_id', 'fluting_gsm_value_id')
    def _compute_drawing(self):
        for wizard in self:
            caption = ' · '.join(filter(None, [
                '%s x %s x %s mm' % (wizard.length, wizard.width, wizard.height),
                wizard.ply_value_id.name,
                wizard.liner_gsm_value_id and wizard.fluting_gsm_value_id and 'L%s/F%s' % (
                    wizard.liner_gsm_value_id.name, wizard.fluting_gsm_value_id.name),
            ]))
            wizard.drawing = carton_drawing.drawing_html(wizard.length, wizard.width, wizard.height, caption)

    def _reel(self, paper_value, gsm_value, deckle_value):
        company = self.company_id
        if not (paper_value and gsm_value and deckle_value):
            return self.env['product.product']
        return company.carton_reel_tmpl_id.product_variant_ids.filtered(
            lambda p: {paper_value, gsm_value, deckle_value} <= set(
                p.product_template_attribute_value_ids.product_attribute_value_id))[:1]

    def _material_cost(self, product):
        """A material's cost per unit (kg): its cost, else (not bought yet) its first vendor's
        price, in the product's unit and the company's currency"""
        if product.standard_price:
            return product.standard_price
        # the first vendor (by sequence: the local ones before the importers), its price per kg
        seller = product._get_filtered_sellers(quantity=None)[:1]
        if not seller:
            return 0.0
        return self._to_company(seller.price_discounted, seller.currency_id)

    def _paper_cost(self, reel, paper_value, gsm_value):
        """The reel's cost (or vendor price), else that of the same paper in another reel width"""
        if reel and self._material_cost(reel):
            return self._material_cost(reel)
        for other in self.company_id.carton_reel_tmpl_id.product_variant_ids.filtered(
                lambda p: {paper_value, gsm_value} <= set(p.product_template_attribute_value_ids.product_attribute_value_id)):
            if cost := self._material_cost(other):
                return cost
        return 0.0

    def _formula(self):
        self.ensure_one()
        if not (self.length > 0 and self.width > 0 and self.height > 0 and self.ply_value_id
                and self.liner_gsm_value_id and self.fluting_gsm_value_id):
            return None
        return carton_formula.compute(
            self.length, self.width, self.height, _number(self.ply_value_id),
            _number(self.liner_gsm_value_id), _number(self.fluting_gsm_value_id), self._deckles(),
            deckle=self.deckle_value_id)

    @api.depends('length', 'width', 'height', 'ply_value_id', 'liner_gsm_value_id', 'fluting_gsm_value_id',
                 'deckle_value_id', 'exchange_rate')
    def _compute_paper_prices(self):
        company = self.env.company
        for wizard in self:
            try:
                result = wizard._formula()
            except ValueError:
                result = None
            if not result:
                continue
            for paper, gsm, fname in ((company.carton_liner_value_id, wizard.liner_gsm_value_id, 'liner_price'),
                                      (company.carton_fluting_value_id, wizard.fluting_gsm_value_id, 'fluting_price')):
                wizard[fname] = wizard._paper_cost(wizard._reel(paper, gsm, result['deckle']), paper, gsm)

    @api.depends('length', 'width', 'height', 'ply_value_id', 'liner_gsm_value_id', 'fluting_gsm_value_id',
                 'deckle_value_id', 'quantity', 'margin_percent', 'liner_price', 'fluting_price', 'exchange_rate')
    def _compute_estimate(self):
        empty = {
            'error': False, 'deckle': False, 'ups': 0, 'trim_percent': 0, 'blank_size': False, 'blank_area': 0,
            'board_area': 0, 'board_gsm': 0, 'weight': 0, 'total_weight': 0, 'material_cost': 0, 'conversion_cost': 0,
            'scrap_credit': 0, 'unit_cost': 0, 'unit_price': 0, 'amount': 0, 'breakdown': False,
            'unit_price_sale': 0, 'amount_sale': 0,
            'liner_reel_id': False, 'fluting_reel_id': False,
            'deckle_comparison': False, 'deckle_note': False, 'cut_summary': False, 'stock_warning': False,
        }
        for wizard in self:
            wizard.update(empty)
            try:
                result = wizard._formula()
            except ValueError as e:
                wizard.error = self.env._(
                    "No reel is wide enough: the blank is %(width)s mm across (width + height), the widest "
                    "reel takes %(max)s mm.", width=e.args[0],
                    max=max([w for _d, w in wizard._deckles()] or [0]) - carton_formula.MIN_EDGE_TRIM)
                continue
            if not result:
                continue
            estimate = wizard._estimate(result)
            wizard.update({
                'deckle': result['deckle'].name,
                'ups': result['ups'],
                'trim_percent': 100 * result['trim'],
                'cut_summary': self.env._("%(deckle)s · %(ups)s across · trim %(trim)s %%",
                                          deckle=result['deckle'].name, ups=result['ups'],
                                          trim='%.1f' % (100 * result['trim'])),
                'blank_size': '%s x %s' % (result['blank_length'], result['blank_width']),
                'blank_area': result['blank'],
                'board_area': result['area'],
                'board_gsm': result['board_gsm'],
                'weight': result['weight'],
                'total_weight': result['weight'] * wizard.quantity,
                'material_cost': estimate['gross'],
                'conversion_cost': estimate['conversion'],
                'scrap_credit': estimate['scrap'],
                'unit_cost': estimate['cost'],
                'unit_price': estimate['price'],
                'amount': estimate['price'] * wizard.quantity,
                'unit_price_sale': wizard._sale_price(estimate['price']),
                'amount_sale': wizard._sale_price(estimate['price']) * wizard.quantity,
                'breakdown': wizard._breakdown_html(estimate),
                'liner_reel_id': estimate['liner_reel'],
                'fluting_reel_id': estimate['fluting_reel'],
                'stock_warning': wizard._stock_warning_html(estimate),
            })
            wizard._compare_deckles(estimate)
            if estimate['cost_share'] >= 100:
                wizard.error = self.env._(
                    "The scrap is worth as much as the materials or more (%(scrap)s a carton): check the Sales Price "
                    "of %(product)s (per kg) and the paper prices.",
                    scrap=format_amount(self.env, result['scrap100'] * estimate['scrap_price'] / 100,
                                        wizard.currency_id),
                    product=wizard.company_id.carton_scrap_product_id.display_name)

    def _sale_price(self, price):
        """A carton's price in the sale currency (0 without a rate), rounded as a price"""
        if self.foreign_currency and not self.exchange_rate:
            return 0.0
        digits = self.env['decimal.precision'].precision_get('Product Price')
        return float_round(self._from_company(price, self.sale_currency_id), precision_digits=digits)

    def _estimate(self, result):
        """The materials per 100 cartons with their cost, and the cost and price of a carton"""
        company = self.company_id
        per100 = result['per100']
        liner_reel = self._reel(company.carton_liner_value_id, self.liner_gsm_value_id, result['deckle'])
        fluting_reel = self._reel(company.carton_fluting_value_id, self.fluting_gsm_value_id, result['deckle'])
        lines = []
        if per100['liner']:
            lines.append(('liner', liner_reel, per100['liner'], self.liner_price))
        if per100['fluting']:
            lines.append(('fluting', fluting_reel, per100['fluting'], self.fluting_price))
        for key, product in (('starch', company.carton_starch_product_id), ('ink', company.carton_ink_product_id),
                             ('wire', company.carton_wire_product_id)):
            if per100[key] and product:
                lines.append((key, product, per100[key], self._material_cost(product)))
        gross100 = sum(qty * price for _k, _p, qty, price in lines)
        scrap_price = company.carton_scrap_product_id.lst_price
        scrap100 = result['scrap100'] * scrap_price if company.carton_scrap_product_id else 0.0
        # as Odoo's BoM cost: the by-product's cost share (its resale value) comes off the material cost
        cost_share = float_round(100 * scrap100 / gross100, precision_digits=2) if gross100 else 0.0
        # Odoo refuses a by-product cost share over 100 %: the scrap would be worth more than the
        # materials (a wrong scrap or paper price), told by _compute_estimate
        cost_share = min(cost_share, 100.0)
        # the machines and labour of the operations the carton's BoM gets (_copy_operations), at
        # their work centers' cost per hour: Odoo's BoM cost has them, the cost share applies to all
        conversion100 = self._conversion_cost100()
        cost = (gross100 + conversion100) / 100 * (1 - cost_share / 100)
        price_digits = self.env['decimal.precision'].precision_get('Product Price')
        return {
            'lines': lines,
            'gross': gross100 / 100,
            'conversion': conversion100 / 100,
            'conversion100': conversion100,
            'scrap': (gross100 + conversion100) / 100 - cost,
            'scrap100': result['scrap100'],
            'scrap_price': scrap_price,
            'cost_share': cost_share,
            'cost': cost,
            'price': float_round(cost * (1 + self.margin_percent / 100), precision_digits=price_digits),
            'liner_reel': liner_reel,
            'fluting_reel': fluting_reel,
            'result': result,
        }

    def _stock_shortages(self, estimate):
        """The materials the quantity needs beyond their free stock (on hand, not reserved):
        [(product, needed, free, short)] in the product's unit"""
        kg = self.env.ref('uom.product_uom_kgm')
        needed = {}
        for _key, product, qty100, _price in estimate['lines']:
            if product:
                needed[product] = needed.get(product, 0.0) + qty100 * self.quantity / 100
        shortages = []
        for product, qty in needed.items():
            uom = product.uom_id
            if uom != kg and uom._has_common_reference(kg):
                qty = kg._compute_quantity(qty, uom, round=False)
            free = product.free_qty
            if uom.compare(qty, free) > 0:
                shortages.append((product, qty, free, qty - free))
        return shortages

    def _stock_warning_html(self, estimate):
        shortages = self._stock_shortages(estimate)
        if not shortages:
            return False
        rows = Markup('').join(Markup(
            '<tr><td>%s</td><td class="text-end">%s</td><td class="text-end">%s</td>'
            '<td class="text-end fw-bold text-danger">%s</td><td>%s</td></tr>') % (
            product.display_name, '%.2f' % needed, '%.2f' % free, '%.2f' % short, product.uom_id.name)
            for product, needed, free, short in shortages)
        return Markup(
            '<div class="fw-bold mb-1">%s</div><table class="table table-sm mb-0"><thead><tr><th>%s</th>'
            '<th class="text-end">%s</th><th class="text-end">%s</th><th class="text-end">%s</th><th>%s</th>'
            '</tr></thead><tbody>%s</tbody></table>') % (
            self.env._("Not enough raw material in stock for %s cartons: buy the shortage before production.",
                       '{:,.0f}'.format(self.quantity)),
            self.env._("Material"), self.env._("Needed"), self.env._("Free stock"), self.env._("Short"),
            self.env._("Unit"), rows)

    def _compare_deckles(self, chosen):
        """Every reel width the blank fits in: blanks across, trim, scrap and cost, the suggested one
        (the least scrap) first. The paper prices are the ones above."""
        options = self._deckle_options()
        if not options:
            return
        currency = self.currency_id
        estimates = []
        for option in options:
            result = carton_formula.compute(
                self.length, self.width, self.height, _number(self.ply_value_id), _number(self.liner_gsm_value_id),
                _number(self.fluting_gsm_value_id), self._deckles(), deckle=option[0])
            estimates.append((option, self._estimate(result)))
        best = estimates[0][1]
        rows = []
        for (deckle, ups, trim_mm, trim), estimate in estimates:
            tags = []
            if deckle == options[0][0]:
                tags.append(Markup('<span class="badge text-bg-success">%s</span>') % self.env._("Suggested"))
            if deckle == chosen['result']['deckle']:
                tags.append(Markup('<span class="badge text-bg-primary">%s</span>') % self.env._("Selected"))
            rows.append(Markup(
                '<tr class="%s"><td>%s %s</td><td class="text-end">%s</td><td class="text-end">%s</td>'
                '<td class="text-end">%s</td><td class="text-end">%s</td><td class="text-end">%s</td></tr>') % (
                'fw-bold' if deckle == chosen['result']['deckle'] else '', deckle.name, Markup(' ').join(tags),
                ups, trim_mm, '%.1f %%' % (100 * trim), '%.2f' % estimate['scrap100'],
                format_amount(self.env, estimate['cost'], currency)))
        self.deckle_comparison = Markup(
            '<table class="table table-sm o_carton_deckles"><thead><tr><th>%s</th><th class="text-end">%s</th>'
            '<th class="text-end">%s</th><th class="text-end">%s</th><th class="text-end">%s</th>'
            '<th class="text-end">%s</th></tr></thead><tbody>%s</tbody></table>') % (
            self.env._("Reel width"), self.env._("Blanks across"), self.env._("Edge trim (mm)"),
            self.env._("Edge trim"), self.env._("Scrap per 100 (kg)"), self.env._("Cost per carton"),
            Markup('').join(rows))
        if chosen['result']['deckle'] != options[0][0]:
            self.deckle_note = self.env._(
                "%(chosen)s gives %(extra)s kg more scrap per 100 cartons than %(best)s, the suggested width, "
                "and costs %(more)s more per carton.",
                chosen=chosen['result']['deckle'].name, best=options[0][0].name,
                extra='%.2f' % (chosen['scrap100'] - best['scrap100']),
                more=format_amount(self.env, chosen['cost'] - best['cost'], currency))

    def _operations_bom(self):
        """The carton BoM whose operations a new carton's BoM gets (see _copy_operations)"""
        return self.env['mrp.bom'].sudo().search([
            ('product_tmpl_id', '=', self.company_id.carton_tmpl_id.id),
            ('operation_ids', '!=', False), ('company_id', 'in', (False, self.company_id.id)),
        ], order='id', limit=1)

    def _conversion_cost100(self):
        """The cost of the operations (machines and labour) for 100 cartons"""
        bom = self._operations_bom()
        if not bom or not bom.product_qty:
            return 0.0
        return sum(bom.operation_ids.mapped('cost')) / bom.product_qty * 100

    def _breakdown_html(self, estimate):
        labels = {
            'liner': self.env._("Liner paper"), 'fluting': self.env._("Fluting paper"),
            'starch': self.env._("Starch"), 'ink': self.env._("Ink"), 'wire': self.env._("Stitching wire"),
        }
        currency = self.currency_id
        rows = []
        for key, product, qty, price in estimate['lines']:
            rows.append(Markup(
                '<tr><td>%s<div class="text-muted small">%s</div></td><td class="text-end">%s</td>'
                '<td class="text-end">%s</td><td class="text-end">%s</td></tr>') % (
                labels.get(key) or product.name, product.display_name or self.env._("no reel of this paper and width"),
                '%.2f' % qty, format_amount(self.env, price, currency), format_amount(self.env, qty * price, currency)))
        if estimate['conversion100']:
            rows.append(Markup(
                '<tr><td>%s<div class="text-muted small">%s</div></td><td/><td/><td class="text-end">%s</td></tr>') % (
                self.env._("Conversion (machines and labour)"),
                self.env._("the operations of the carton's BoM, at the work centers' cost per hour"),
                format_amount(self.env, estimate['conversion100'], currency)))
        rows.append(Markup(
            '<tr class="text-muted"><td>%s</td><td class="text-end">%s</td><td class="text-end">%s</td>'
            '<td class="text-end">-%s</td></tr>') % (
            self.env._("Scrap (trim and slots) sold, %s %% of the cost", estimate['cost_share']),
            '%.2f' % estimate['scrap100'], format_amount(self.env, estimate['scrap_price'], currency),
            format_amount(self.env, estimate['scrap'] * 100, currency)))
        return Markup(
            '<table class="table table-sm o_carton_breakdown"><thead><tr><th>%s</th><th class="text-end">%s</th>'
            '<th class="text-end">%s</th><th class="text-end">%s</th></tr></thead><tbody>%s</tbody></table>') % (
            self.env._("Materials for 100 cartons"), self.env._("kg"), self.env._("Cost / kg"),
            self.env._("Cost"), Markup('').join(rows))

    # the cartons there are already, at their sales price
    @api.depends('length', 'width', 'height', 'ply_value_id', 'liner_gsm_value_id', 'fluting_gsm_value_id')
    def _compute_variant_id(self):
        for wizard in self:
            wizard.variant_id = wizard._find_variant()

    def _specification(self, variant):
        """(size, ply value, (liner GSM, fluting GSM)) of a carton product, by its attributes"""
        company = self.company_id
        size, papers = False, False
        ply = self.env['product.attribute.value']
        for value in variant.product_template_attribute_value_ids.product_attribute_value_id:
            if value.attribute_id == company.carton_ply_attribute_id:
                ply = value
            elif value.attribute_id == company.carton_size_attribute_id:
                match = SIZE_RE.search(value.name or '')
                size = match and tuple(int(g) for g in match.groups())
            elif value.attribute_id == company.carton_grade_attribute_id:
                match = GRADE_RE.search(value.name or '')
                papers = match and tuple(int(g) for g in match.groups())
        return size, ply, papers

    def _find_variant(self):
        """The carton product of this size, ply and paper: all of them, the size alone is not enough"""
        size = (self.length, self.width, self.height)
        if min(size) <= 0 or not (self.ply_value_id and self.liner_gsm_value_id and self.fluting_gsm_value_id):
            return self.env['product.product']
        wanted = (size, self.ply_value_id, (_number(self.liner_gsm_value_id), _number(self.fluting_gsm_value_id)))
        return self.company_id.carton_tmpl_id.product_variant_ids.filtered(
            lambda p: self._specification(p) == wanted)[:1]

    def _customer_pricelist(self):
        """The pricelist the quotation has or, from a lead, will have"""
        if self.order_id:
            return self.order_id.pricelist_id
        lead = self.lead_id
        partner = lead.partner_id or self.env['res.partner'].new({'country_id': lead.country_id.id})
        return partner.with_company(self.company_id).property_product_pricelist

    def _variant_sales_price(self):
        """The existing carton's own Sales Price, in the company's currency"""
        variant = self.variant_id.with_company(self.company_id)
        price, currency = variant.lst_price, variant.currency_id
        if currency and currency != self.currency_id:
            price = currency._convert(price, self.currency_id, self.company_id, fields.Date.context_today(self),
                                      round=False)
        return price

    def _pricelist_price(self, pricelist):
        """(price, currency) of the existing carton on a pricelist, for the quantity"""
        variant = self.variant_id._origin  # pricelist rules compare ids: in an onchange the record has a new one
        currency = pricelist.currency_id or self.currency_id
        return pricelist._get_product_price(
            variant, self.quantity or 1.0, currency=currency, date=fields.Datetime.now()), currency

    @api.depends('variant_id', 'order_id', 'lead_id', 'exchange_rate')
    def _compute_existing(self):
        for wizard in self:
            pricelist = wizard._customer_pricelist()
            currency = wizard.order_id.currency_id or pricelist.currency_id or wizard.currency_id
            wizard.existing_currency_id = currency
            wizard.existing_foreign = currency != wizard.currency_id
            price = wizard._variant_sales_price() if wizard.variant_id else 0.0
            wizard.existing_sales_price = price
            # without a rate it has no price in the sale currency: the Estimation asks for the rate
            no_rate = wizard.existing_foreign and currency == wizard.sale_currency_id and not wizard.exchange_rate
            wizard.has_existing_price = bool(wizard.variant_id) and not no_rate and (
                price > 0 or wizard._pricelist_price(pricelist)[0] > 0)
            wizard.existing_cost = (wizard._existing_cost_values(price)['unit_cost'] if wizard.has_existing_price
                                    else 0.0)

    @api.depends('variant_id')
    def _compute_existing_basis(self):
        """The product's Sales Price; the pricelist for a carton without one. Again for another carton"""
        for wizard in self:
            wizard.existing_basis = ('pricelist' if wizard.has_existing_price and wizard.existing_sales_price <= 0
                                     else 'sales_price')

    @api.depends('order_id', 'lead_id')
    def _compute_existing_pricelist_id(self):
        for wizard in self:
            wizard.existing_pricelist_id = wizard._customer_pricelist()

    def _basis_price(self):
        """The price per carton of the Sales Price or of the pricelist, in the currency of the offer: as it
        is in that currency (0.323), else converted and rounded"""
        if not self.has_existing_price:
            return 0.0
        price, currency = self.existing_sales_price, self.currency_id
        if self.existing_basis == 'pricelist':
            price, currency = self._pricelist_price(self.existing_pricelist_id)
        return price if currency == self.existing_currency_id else self._offer_price(price * self._rate_of(currency))

    def _offer_price(self, price):
        """A price per carton of the company's currency in the one the carton is offered in, rounded as a price"""
        digits = self.env['decimal.precision'].precision_get('Product Price')
        return float_round(price / self._existing_rate(), precision_digits=digits)

    @api.depends('existing_basis', 'existing_pricelist_id', 'variant_id', 'quantity', 'order_id', 'lead_id',
                 'exchange_rate')
    def _compute_existing_margin(self):
        """What the Sales Price or the pricelist leaves. With "Margin": the one given stays, starting from
        what the price left before"""
        for wizard in self:
            if wizard.existing_basis == 'margin':
                continue
            price = wizard._basis_price() * wizard._existing_rate()
            wizard.existing_margin = 100 * (price - wizard.existing_cost) / price if price > 0 else 0.0

    @api.depends('existing_basis', 'existing_pricelist_id', 'existing_margin', 'variant_id', 'quantity', 'order_id',
                 'lead_id', 'exchange_rate')
    def _compute_existing_price(self):
        for wizard in self:
            if wizard.existing_basis == 'margin':
                price = (wizard._offer_price(wizard.existing_cost / (1 - wizard.existing_margin / 100))
                         if wizard.has_existing_price and wizard.existing_margin < 100 else 0.0)
            else:
                price = wizard._basis_price()
            wizard.existing_price = price
            wizard.existing_amount = price * wizard.quantity
            wizard.existing_price_company = price * wizard._existing_rate()
            wizard.existing_below_cost = price > 0 and wizard.currency_id.compare_amounts(
                wizard.existing_price_company, wizard.existing_cost) < 0

    @api.onchange('existing_margin')
    def _onchange_existing_margin(self):
        if self.existing_basis == 'margin' and self.existing_margin >= 100:
            raise ValidationError(self.env._("The margin is a share of the price: it stays below 100 %."))

    @api.depends('margin_percent')
    def _compute_price_margin(self):
        for wizard in self:
            markup = wizard.margin_percent
            wizard.price_margin = 100 * markup / (100 + markup) if markup > -100 else 0.0

    def _check_existing_price(self):
        if self.existing_price <= 0:
            raise UserError(self.env._("This carton has no price that way: choose the Sales Price, a pricelist with a "
                                       "price for it, or a margin below 100 %."))

    @api.depends('has_existing_price', 'estimate_anyway')
    def _compute_use_existing(self):
        for wizard in self:
            wizard.use_existing = wizard.has_existing_price and not wizard.estimate_anyway

    def _bom_estimate(self, bom):
        """The cost of the existing carton from its own BoM, as `_estimate` gives it: its materials at
        today's cost (not bought yet: the vendor's price), its operations, less its scrap"""
        company = self.company_id
        per100 = 100 / bom.uom_id._compute_quantity(bom.product_qty, bom.product_tmpl_id.uom_id, round=False)
        keys = {company.carton_starch_product_id: 'starch', company.carton_ink_product_id: 'ink',
                company.carton_wire_product_id: 'wire'}
        lines = []
        for line in bom.bom_line_ids:
            product = line.product_id
            if line._skip_bom_line(self.variant_id):
                continue
            key, price = keys.get(product), 0.0
            if product.product_tmpl_id == company.carton_reel_tmpl_id:
                values = product.product_template_attribute_value_ids.product_attribute_value_id
                gsm = values.filtered(lambda v: v.attribute_id == company.carton_gsm_attribute_id)
                for name, paper in (('liner', company.carton_liner_value_id),
                                    ('fluting', company.carton_fluting_value_id)):
                    if paper in values:
                        key, price = name, self._paper_cost(product, paper, gsm)
            qty = line.uom_id._compute_quantity(line.product_qty, product.uom_id, round=False) * per100
            lines.append((key, product, qty, price or self._material_cost(product)))
        gross100 = sum(qty * price for _k, _p, qty, price in lines)
        conversion100 = sum(bom.operation_ids.mapped('cost')) * per100 + bom.extra_cost * 100
        cost_share = sum(bom.byproduct_ids.mapped('cost_share'))
        scrap = (gross100 + conversion100) / 100 * cost_share / 100
        return {
            'lines': lines,
            'gross': gross100 / 100,
            'conversion': conversion100 / 100,
            'conversion100': conversion100,
            'scrap': scrap,
            'scrap100': sum(b.uom_id._compute_quantity(b.product_qty, b.product_id.uom_id, round=False)
                            for b in bom.byproduct_ids) * per100,
            'scrap_price': company.carton_scrap_product_id.lst_price,
            'cost_share': cost_share,
            'cost': (gross100 + conversion100) / 100 - scrap,
        }

    def _existing_cost_values(self, price):
        """The cost of the existing carton on a saved estimation, and the markup of its sales price
        (`price`, in the company's currency) on it: from its BoM, else (none) the formula's"""
        variant = self.variant_id
        bom = self.env['mrp.bom'].sudo()._bom_find(variant, company_id=self.company_id.id).get(variant)
        estimate = None
        if bom:
            estimate = self._bom_estimate(bom)
        elif not self.error and self.deckle:
            estimate = self._estimate(self._formula())
        cost = estimate and estimate['cost'] or variant.with_company(self.company_id).standard_price
        return {
            'unit_cost': cost, 'margin_percent': 100 * (price - cost) / cost if cost else 0.0,
            'material_cost': estimate['gross'] if estimate else 0.0,
            'conversion_cost': estimate['conversion'] if estimate else 0.0,
            'scrap_credit': estimate['scrap'] if estimate else 0.0,
            'breakdown': self._breakdown_html(estimate) if estimate else False,
        }

    def _existing_rate(self):
        """The company's currency per unit of the offer's"""
        return self._rate_of(self.existing_currency_id)

    def _rate_of(self, currency):
        """The company's currency per unit of `currency`: at the estimate's rate for the sale currency"""
        company_currency = self.currency_id
        if not currency or currency == company_currency:
            return 1.0
        if currency == self.sale_currency_id and self.exchange_rate:
            return self.exchange_rate
        return currency._get_conversion_rate(currency, company_currency, self.company_id,
                                             fields.Date.context_today(self))

    def _update_existing_cost(self):
        """The existing carton's Cost, as its Compute Price from BoM: the one shown with its sales price.
        The sales price is not touched."""
        variant = self.variant_id.sudo().with_company(self.company_id)
        cost = self.existing_cost
        if cost and self.env['mrp.bom'].sudo()._bom_find(variant, company_id=self.company_id.id).get(variant) \
                and self.currency_id.compare_amounts(cost, variant.standard_price):
            variant.standard_price = cost

    def _existing_values(self):
        """What a saved estimation has for an existing carton: its sales price, and the cost of its BoM"""
        currency, rate = self.existing_currency_id, self._existing_rate()
        price = self.existing_price * rate
        weight = self.weight or self.variant_id.weight
        return {
            'sales_price': self.existing_price, 'sale_currency_id': currency.id, 'exchange_rate': rate,
            'unit_price': price, 'amount': price * self.quantity,
            'unit_price_sale': self.existing_price, 'amount_sale': self.existing_amount,
            'weight': weight, 'total_weight': weight * self.quantity,
            'deckle_comparison': False,
            **self._existing_cost_values(price),
        }

    # the carton's attribute values: existing ones, by their numbers (not their names)
    def _size_value(self, create=False):
        attribute = self.company_id.carton_size_attribute_id
        wanted = (self.length, self.width, self.height)
        for value in attribute.value_ids:
            match = SIZE_RE.search(value.name or '')
            if match and tuple(int(g) for g in match.groups()) == wanted:
                return value
        if create:
            return self.env['product.attribute.value'].sudo().create({
                'attribute_id': attribute.id, 'name': '%sx%sx%s mm' % wanted})
        return self.env['product.attribute.value']

    def _grade_value(self, create=False):
        attribute = self.company_id.carton_grade_attribute_id
        wanted = (_number(self.liner_gsm_value_id), _number(self.fluting_gsm_value_id))
        for value in attribute.value_ids:
            match = GRADE_RE.search(value.name or '')
            if match and tuple(int(g) for g in match.groups()) == wanted:
                return value
        if create:
            return self.env['product.attribute.value'].sudo().create({
                'attribute_id': attribute.id, 'name': 'L%s/F%s' % wanted})
        return self.env['product.attribute.value']

    # insert
    def _check_estimate(self):
        self.ensure_one()
        if self.error:
            raise UserError(self.error)
        if not self.unit_cost:
            raise UserError(self.env._("No cost: give the price of the papers."))
        result = self._formula()
        for reel in (self.liner_reel_id, self.fluting_reel_id):
            if not reel:
                raise UserError(self.env._(
                    "There is no paper reel of this paper and GSM in %s width: add it to the paper reel product "
                    "first.", result['deckle'].name))
        return result

    def _ensure_product(self):
        """The carton variant, created with its BoM when new: (variant, created)"""
        result = self._check_estimate()
        company = self.company_id
        variant = self.variant_id
        created = False
        if not variant:
            template = company.carton_tmpl_id.sudo()
            values = self.ply_value_id | self._size_value(create=True) | self._grade_value(create=True)
            variant = template._carton_ensure_variant(values)
            if not variant:
                raise UserError(self.env._("The carton variant could not be created."))
            created = True
        variant = variant.sudo()
        if not variant.active:
            variant.active = True
        if not variant.image_variant_1920:
            # its drawing to scale, the box and its blank (an image of its own is kept)
            variant.image_variant_1920 = carton_drawing.drawing_png(self.length, self.width, self.height)
        if not self.env['mrp.bom'].sudo()._bom_find(variant, company_id=company.id).get(variant):
            bom = self._create_bom(variant, result)
            vals = {'weight': result['weight'], 'volume': result['volume']}
            if company.carton_code_prefix and not variant.default_code:
                vals['default_code'] = '%s-%sP-%sX%sX%s-L%sF%s' % (
                    company.carton_code_prefix, _number(self.ply_value_id), self.length, self.width, self.height,
                    _number(self.liner_gsm_value_id), _number(self.fluting_gsm_value_id))
            siblings = (variant.product_tmpl_id.product_variant_ids - variant)
            if 'hs_code' in variant._fields and not variant.hs_code and siblings[:1].hs_code:
                vals['hs_code'] = siblings[:1].hs_code
            variant.write(vals)
            if all(bom.bom_line_ids.product_id.mapped('standard_price')):
                variant.button_bom_cost()
            else:
                # a material not bought yet (no cost): Compute Price from BoM would leave it out,
                # the estimate's cost has it at its vendor price
                variant.standard_price = self.unit_cost
        if created:
            # its Sales Price: the estimation's price, or the customer's offer when one is registered
            # (a quotation without the pricelist too)
            estimation = self.estimation_id
            variant.lst_price = estimation._quotation_price(company.currency_id, 'customer') \
                if estimation and estimation.customer_offer_price else self.unit_price
        if created and company.carton_pricelist_id:
            pricelist = company.carton_pricelist_id.sudo()
            # rounded as the estimation's price: what the first quotation had, the next one gets
            price = float_round(self._from_company(self.unit_price, pricelist.currency_id),
                                precision_digits=self.env['decimal.precision'].precision_get('Product Price'))
            pricelist.item_ids = [Command.create({
                'applied_on': '0_product_variant',
                'product_tmpl_id': variant.product_tmpl_id.id,
                'product_id': variant.id,
                'compute_price': 'fixed',
                'fixed_price': price,
            })]
        return variant.sudo(False), created

    def _create_bom(self, variant, result):
        estimate = self._estimate(result)
        company = self.company_id
        kg = self.env.ref('uom.product_uom_kgm')
        lines = [Command.create({'product_id': product.id, 'product_qty': qty, 'uom_id': kg.id})
                 for _key, product, qty, _price in estimate['lines']]
        byproducts = []
        if company.carton_scrap_product_id and estimate['scrap100']:
            byproducts.append(Command.create({
                'product_id': company.carton_scrap_product_id.id, 'product_qty': estimate['scrap100'],
                'uom_id': kg.id, 'cost_share': estimate['cost_share']}))
        bom = self.env['mrp.bom'].sudo().create({
            'product_tmpl_id': variant.product_tmpl_id.id,
            'product_id': variant.id,
            'product_qty': 100,
            'uom_id': variant.uom_id.id,
            'type': 'normal',
            'company_id': company.id,
            'bom_line_ids': lines,
            'byproduct_ids': byproducts,
        })
        self._copy_operations(bom)
        return bom

    def _copy_operations(self, bom):
        """The operations of another carton's BoM (the same work centers and times per 100), each
        material and the scrap consumed / produced at the same operation as there"""
        model = self.env['mrp.bom'].sudo()
        source = model.search([
            ('product_tmpl_id', '=', bom.product_tmpl_id.id), ('id', '!=', bom.id),
            ('operation_ids', '!=', False), ('company_id', 'in', (False, bom.company_id.id)),
        ], order='id', limit=1)
        if not source:
            return
        operations = {}
        for operation in source.operation_ids:
            operations[operation] = operation.copy({'bom_id': bom.id})
        for line in bom.bom_line_ids:
            # the same product, else the same template (another paper reel of the same kind)
            other = source.bom_line_ids.filtered(lambda l: l.product_id == line.product_id)[:1] or \
                source.bom_line_ids.filtered(lambda l: l.product_tmpl_id == line.product_tmpl_id)[:1]
            if other.operation_id:
                line.operation_id = operations[other.operation_id]
        for byproduct in bom.byproduct_ids:
            other = source.byproduct_ids.filtered(lambda b: b.product_id == byproduct.product_id)[:1]
            if other.operation_id:
                byproduct.operation_id = operations[other.operation_id]

    def _save_estimation(self, existing=None):
        """Keep this estimation (its inputs and results) for the sales team: the saved one of this
        Estimation is updated, else a new one. `existing`: whether the carton is offered as an existing
        one, for a caller that just created it (it exists now, but was estimated)"""
        self.ensure_one()
        if existing is None:
            existing = self.use_existing
        if self.error and not existing:
            raise UserError(self.error)
        if not self.deckle and not existing:
            raise UserError(self.env._("Give the carton's size, ply and paper first."))
        vals = {'sales_price': 0.0}
        for fname in ESTIMATION_FIELDS:
            value = self[fname]
            vals[fname] = value.id if isinstance(value, models.BaseModel) else value
        if existing:
            self._check_existing_price()
            vals.update(self._existing_values())
            self._update_existing_cost()
        vals['variant_id'] = self._find_variant().id  # the one just inserted too
        vals['drawing'] = carton_drawing.drawing_png(self.length, self.width, self.height)
        if self.estimation_id:
            self.estimation_id.write(vals)
        else:
            self.estimation_id = self.env['carton.estimation'].create(vals)
        return self.estimation_id

    def _reopen(self):
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
                'view_mode': 'form', 'views': [(False, 'form')], 'target': 'new', 'name': self.env._("Carton Estimation")}

    def action_save(self):
        estimation = self._save_estimation()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'type': 'success', 'message': self.env._("Estimation saved: %s", estimation.name),
                       'next': self._reopen()},
        }

    def action_send_to_customer(self):
        return self._save_estimation().action_send_to_customer()

    def action_insert_product(self):
        existing = self.use_existing
        variant, created = self._ensure_product()
        self._save_estimation(existing)
        message = (self.env._("Carton created, with its BoM: %s", variant.display_name) if created
                   else self.env._("The carton exists already: %s", variant.display_name))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'type': 'success', 'message': message, 'next': {'type': 'ir.actions.act_window_close'}},
        }

    def action_create_quotation(self):
        """From a lead: a new quotation of the lead (its customer, created from the lead's contact
        when missing) with the carton at the estimated price, or an existing carton at its sales
        price; the lead's Expected Revenue, when not set, becomes that amount"""
        lead = self.lead_id
        if not lead:
            raise UserError(self.env._("Open the Estimation from a lead to make its quotation."))
        if not lead.partner_id:
            lead._handle_partner_assignment(create_missing=True)
        if not lead.partner_id:
            raise UserError(self.env._("Set the lead's customer (or its contact name / company) first."))
        existing = self.use_existing
        # the price chosen, before the quotation: its currency can be another one
        if existing:
            self._check_existing_price()
        price, currency, rate = self.existing_price, self.existing_currency_id, self._existing_rate()
        amount = self.amount
        order = self.env['sale.order'].with_context(lead._prepare_opportunity_quotation_context()).create({})
        self.order_id = order
        if existing:
            self._insert_existing(price if self.existing_currency_id == currency else self._offer_price(price * rate))
            amount = order.order_line.price_unit * self.quantity * self._existing_rate()
        else:
            self.action_insert_order_line()  # saves the estimation, with the quotation
        if not lead.expected_revenue:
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

    def action_insert_order_line(self):
        if not self.order_id:
            raise UserError(self.env._("Open the Estimation from a quotation to add it to the quotation."))
        if self.order_id.state not in ('draft', 'sent'):
            raise UserError(self.env._("Only a quotation can get new lines."))
        if self.use_existing:
            self._check_existing_price()
            return self._insert_existing(self.existing_price)
        variant, _created = self._ensure_product()
        order = self.order_id
        price = self._from_company(self.unit_price, order.currency_id)
        line = self.env['sale.order.line'].create({
            'order_id': order.id,
            'product_id': variant.id,
            'product_uom_qty': self.quantity,
        })
        line.price_unit = price
        self._save_estimation(existing=False)
        return {'type': 'ir.actions.act_window_close'}

    def _insert_existing(self, price):
        """The existing carton on the quotation, at the price of this offer, whatever the quotation's
        pricelist gives: no estimation is made or saved"""
        variant = self._existing_product()
        line = self.env['sale.order.line'].create({
            'order_id': self.order_id.id,
            'product_id': variant.id,
            'product_uom_qty': self.quantity,
        })
        line.write({'price_unit': price, 'discount': 0.0})
        return {'type': 'ir.actions.act_window_close'}

    def _existing_product(self):
        """The existing carton, its BoM made when it has none (and it can be estimated)"""
        variant = self.variant_id
        if (not self.env['mrp.bom'].sudo()._bom_find(variant, company_id=self.company_id.id).get(variant)
                and self.unit_cost and not self.error and self.liner_reel_id and self.fluting_reel_id):
            self._ensure_product()  # its price stays
        if self.use_existing:
            self._update_existing_cost()
        return variant
