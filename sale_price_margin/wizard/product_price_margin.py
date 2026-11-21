from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tools import float_round


class ProductPriceMarginWizard(models.TransientModel):
    """Sales price = cost x (1 + margin %), for the selected products.

    Odoo keeps one Sales Price per product template: the variants of a template with several
    variants share it (writing a variant's Sales Price is ignored). Their own price is a fixed
    price rule of a pricelist, so they get the new price there."""
    _name = 'product.price.margin.wizard'
    _description = "Update Sales Price from Cost"

    product_ids = fields.Many2many('product.product', string="Products", required=True)
    margin_percent = fields.Float(string="Margin on Cost (%)", required=True, default=30.0, digits=(16, 2))
    pricelist_id = fields.Many2one(
        'product.pricelist', string="Pricelist",
        default=lambda self: self._default_pricelist(),
        help="Where the variants of products with several variants get their price, as a fixed price.")
    has_variants = fields.Boolean(compute='_compute_counts')
    single_count = fields.Integer(compute='_compute_counts')
    variant_count = fields.Integer(compute='_compute_counts')
    no_cost_count = fields.Integer(compute='_compute_counts')

    @api.model
    def _default_pricelist(self):
        # the first pricelist (by sequence): the one Odoo gives the customers by default
        return self.env['product.pricelist'].search([('company_id', 'in', [self.env.company.id, False])], limit=1)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        model, ids = self.env.context.get('active_model'), self.env.context.get('active_ids') or []
        if 'product_ids' in fields_list and ids:
            if model == 'product.product':
                res['product_ids'] = [Command.set(ids)]
            elif model == 'product.template':
                res['product_ids'] = [Command.set(self.env['product.template'].browse(ids).product_variant_ids.ids)]
        return res

    @api.constrains('margin_percent')
    def _check_margin_percent(self):
        for wizard in self:
            if not 1 <= wizard.margin_percent <= 100:
                raise ValidationError(self.env._("The margin is between 1 and 100 %."))

    @api.depends('product_ids')
    def _compute_counts(self):
        for wizard in self:
            multi = wizard.product_ids.filtered(lambda p: p._sale_price_is_shared())
            wizard.has_variants = bool(multi)
            wizard.variant_count = len(multi)
            wizard.single_count = len(wizard.product_ids - multi)
            wizard.no_cost_count = len(wizard.product_ids.filtered(lambda p: not p.standard_price))

    def _new_price(self, product, currency):
        price = product.standard_price * (1 + self.margin_percent / 100)
        company = self.env.company
        if currency and currency != company.currency_id:
            price = company.currency_id._convert(price, currency, company, fields.Date.context_today(self))
        return float_round(price, precision_digits=self.env['decimal.precision'].precision_get('Product Price'))

    def action_apply(self):
        self.ensure_one()
        products = self.product_ids.filtered('standard_price')
        multi = products.filtered(lambda p: p._sale_price_is_shared())
        if multi and not self.pricelist_id:
            raise UserError(self.env._(
                "Choose a pricelist: products with several variants share one Sales Price, "
                "each variant gets its price as a fixed price on the pricelist."))
        for product in products - multi:
            product.lst_price = self._new_price(product, product.currency_id)
        Item = self.env['product.pricelist.item']
        for product in multi:
            price = self._new_price(product, self.pricelist_id.currency_id)
            item = Item.search([
                ('pricelist_id', '=', self.pricelist_id.id), ('applied_on', '=', '0_product_variant'),
                ('product_id', '=', product.id), ('compute_price', '=', 'fixed'),
                ('min_quantity', '<=', 1), ('date_start', '=', False), ('date_end', '=', False),
            ], limit=1)
            if item:
                item.fixed_price = price
            else:
                Item.create({
                    'pricelist_id': self.pricelist_id.id,
                    'applied_on': '0_product_variant',
                    'product_tmpl_id': product.product_tmpl_id.id,
                    'product_id': product.id,
                    'compute_price': 'fixed',
                    'fixed_price': price,
                })
        skipped = len(self.product_ids) - len(products)
        message = self.env._("%(count)s sales prices updated (cost + %(margin)s %%).",
                             count=len(products), margin=('%.2f' % self.margin_percent).rstrip('0').rstrip('.'))
        if skipped:
            message += ' ' + self.env._("%s skipped: no cost.", skipped)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'warning' if skipped else 'success',
                'message': message,
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }


class ProductProduct(models.Model):
    _inherit = 'product.product'

    def _sale_price_is_shared(self):
        """Whether this variant shares its template's Sales Price with other variants"""
        self.ensure_one()
        template = self.product_tmpl_id
        return len(template.with_context(active_test=False).product_variant_ids) > 1 or template.has_configurable_attributes
