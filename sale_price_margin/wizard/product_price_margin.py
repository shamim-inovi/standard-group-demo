from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tools import float_round


class ProductPriceMarginWizard(models.TransientModel):
    """Sales Price = cost / (1 - margin %), for the selected products and variants.

    In Odoo 20 each variant stores its own Sales Price (`product.product.lst_price`): it is
    written there, also for the variants of a product with several variants. A product without a
    cost gets a Sales Price of 0."""
    _name = 'product.price.margin.wizard'
    _description = "Update Sales Price from Cost"

    product_ids = fields.Many2many('product.product', string="Products", required=True)
    margin_percent = fields.Float(string="Margin %", required=True, default=30.0, digits=(16, 2),
                                  help="The share of the Sales Price that is not cost: price = cost / (1 - margin). "
                                       "A margin of 30 % on a cost of 70 is a price of 100.")
    product_count = fields.Integer(compute='_compute_counts')
    no_cost_count = fields.Integer(compute='_compute_counts')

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
            if not 1 <= wizard.margin_percent <= 99:
                raise ValidationError(self.env._("The margin is between 1 and 99 % of the Sales Price."))

    @api.depends('product_ids')
    def _compute_counts(self):
        for wizard in self:
            wizard.product_count = len(wizard.product_ids)
            wizard.no_cost_count = len(wizard.product_ids.filtered(lambda p: not p.standard_price))

    def _new_price(self, product, currency=None):
        """cost / (1 - margin), in `currency` (the product's by default); 0 without a cost"""
        if not product.standard_price:
            return 0.0
        price = product.standard_price / (1 - self.margin_percent / 100)
        currency = currency or product.currency_id
        if product.cost_currency_id != currency:
            price = product.cost_currency_id._convert(
                price, currency, self.env.company, fields.Date.context_today(self), round=False)
        return float_round(price, precision_digits=self.env['decimal.precision'].precision_get('Product Price'))

    def action_apply(self):
        self.ensure_one()
        for product in self.product_ids:
            product.lst_price = self._new_price(product)
        no_cost = self.no_cost_count
        message = self.env._("%(count)s sales prices updated (a margin of %(margin)s %%).",
                             count=len(self.product_ids), margin=('%.2f' % self.margin_percent).rstrip('0').rstrip('.'))
        if no_cost:
            message += ' ' + self.env._("%s without a cost: Sales Price 0.", no_cost)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'warning' if no_cost else 'success',
                'message': message,
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }
