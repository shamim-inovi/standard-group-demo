from odoo import api, fields, models
from odoo.exceptions import UserError


class ProductPricelistMarginWizard(models.TransientModel):
    """The selected products' and variants' fixed price on a pricelist = cost / (1 - margin %), in the
    pricelist's currency: their price there is updated, or added when there is none.

    Only the price for any quantity, at any time: the rules of a variant for a larger quantity, a
    period or a packaging stay. A product without a cost is skipped, its price stays."""
    _name = 'product.pricelist.margin.wizard'
    _inherit = 'product.price.margin.wizard'
    _description = "Update Pricelist from Cost"

    pricelist_id = fields.Many2one('product.pricelist', string="Pricelist", required=True,
                                   domain="[('company_id', 'in', (False, allowed_company_ids[0]))]")
    currency_id = fields.Many2one(related='pricelist_id.currency_id')
    update_count = fields.Integer(string="Prices to Update", compute='_compute_rule_counts')
    add_count = fields.Integer(string="Prices to Add", compute='_compute_rule_counts')
    wider_count = fields.Integer(compute='_compute_rule_counts',
                                 help="Products priced now by a wider rule of the pricelist (their category, all "
                                      "products), e.g. a discount on another pricelist")
    special_count = fields.Integer(compute='_compute_rule_counts',
                                   help="Products with a price for a larger quantity, a period or a packaging")

    def _product_rules(self):
        """{product: (the rule of its price for any quantity, its other rules)} on the pricelist. A product
        with a single variant: the rule of the product counts too"""
        self.ensure_one()
        products = self.product_ids._origin
        rules = self.env['product.pricelist.item'].search([
            ('pricelist_id', '=', self.pricelist_id._origin.id), '|', ('product_id', 'in', products.ids),
            '&', ('product_id', '=', False), ('product_tmpl_id', 'in', products.product_tmpl_id.ids)])
        result = {}
        for product in products:
            own = rules.filtered(lambda r: r.product_id == product or (
                not r.product_id and r.product_tmpl_id == product.product_tmpl_id
                and product.product_tmpl_id.product_variant_count == 1))
            # in Odoo's order: the first one is the one it applies
            plain = own.filtered(lambda r: r.min_quantity <= 1 and not r.date_start and not r.date_end
                                 and r.uom_id in (self.env['uom.uom'], product.uom_id))
            result[product] = plain[:1], own - plain
        return result

    @api.depends('product_ids', 'pricelist_id')
    def _compute_rule_counts(self):
        for wizard in self:
            update = add = wider = special = 0
            if wizard.pricelist_id:
                for product, (rule, others) in wizard._product_rules().items():
                    if not product.standard_price:
                        continue
                    update += bool(rule)
                    add += not rule
                    special += bool(others)
                    if not rule:
                        applied = self.env['product.pricelist.item'].browse(
                            wizard.pricelist_id._origin._get_product_rule(product, 1.0))
                        wider += applied.applied_on in ('1_product', '2_product_category', '3_global')
            wizard.update({'update_count': update, 'add_count': add, 'wider_count': wider, 'special_count': special})

    def action_apply(self):
        self.ensure_one()
        currency = self.pricelist_id.currency_id
        updated, added, skipped = 0, [], 0
        for product, (rule, _others) in self._product_rules().items():
            price = self._new_price(product, currency)
            if not price:
                skipped += 1
            elif rule:
                vals = {'fixed_price': price}
                if rule.compute_price != 'fixed':  # as the pricelist's form does
                    vals.update(compute_price='fixed', base='list_price', base_pricelist_id=False, price_discount=0.0,
                                price_surcharge=0.0, price_round=0.0, price_min_margin=0.0, price_max_margin=0.0)
                rule.write(vals)
                updated += 1
            else:
                added.append({
                    'pricelist_id': self.pricelist_id.id,
                    'applied_on': '0_product_variant',
                    'product_tmpl_id': product.product_tmpl_id.id,
                    'product_id': product.id,
                    'compute_price': 'fixed',
                    'fixed_price': price,
                })
        if not updated and not added:
            raise UserError(self.env._("None of these products has a cost: there is no price to put on the pricelist. "
                                       "Compute their cost first, e.g. with Compute Price from BoM."))
        self.env['product.pricelist.item'].create(added)
        message = self.env._(
            "%(pricelist)s: %(updated)s prices updated, %(added)s added (a margin of %(margin)s %%).",
            pricelist=self.pricelist_id.name, updated=updated, added=len(added),
            margin=('%.2f' % self.margin_percent).rstrip('0').rstrip('.'))
        if skipped:
            message += ' ' + self.env._("%s without a cost: not changed.", skipped)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'warning' if skipped else 'success',
                'message': message,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
