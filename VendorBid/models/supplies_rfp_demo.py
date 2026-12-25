import math
import random
from datetime import timedelta

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import float_round

from ..utils.demo_data import DEMO_PORTS, DEMO_SUPPLIERS

DEMO_QUOTATION_COUNT = 5
# the offers around the reference price, in thousandths of it: within 4 % above or below, never the
# reference itself; one vendor at least 1.5 % below, so still below with the insurance estimated on a CFR
DEMO_PRICE_OFFSETS = [offset for offset in range(-40, 41) if offset]
DEMO_LOW_OFFSETS = [offset for offset in DEMO_PRICE_OFFSETS if offset <= -15]
# the reference price without a vendor's quotation nor a cost: per ton for a product bought by weight
DEMO_FALLBACK_PRICE_USD = 1200.0
DEMO_VENDOR_COUNTRIES = ('CN', 'MY', 'BD', 'CN', 'MY')
DEMO_SPECS = (
    '',
    'Same grade; moisture 7-9 %, Cobb 60 below 35 g/m2',
    'Equivalent grade from our own mill, mill test certificate with each lot',
    '',
    'Recycled fibre; GSM tolerance +/- 4 %',
)


class ResCompany(models.Model):
    _inherit = 'res.company'

    vb_demo_mode = fields.Boolean(
        string='Procurement Demo Mode',
        help="Open requisitions show a Demo Quotations button: it makes vendors' quotations, as if sent "
             "from the portal, to show the comparison, the CS and the approval without the vendors")


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    vb_demo_mode = fields.Boolean(related='company_id.vb_demo_mode', readonly=False)


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    vb_is_demo = fields.Boolean(string='Demo Quotation', copy=False, readonly=True,
                                help="Made by Demo Quotations (demo mode), not sent by the vendor")


class SuppliesRfp(models.Model):
    _inherit = 'supplies.rfp'

    vb_demo_mode = fields.Boolean(compute='_compute_vb_demo_mode')

    @api.depends_context('company')
    def _compute_vb_demo_mode(self):
        self.vb_demo_mode = self.env.company.vb_demo_mode

    def action_vb_demo_quotations(self):
        """Demo mode: five vendors' quotations, sent for review as from the portal (vendors of the
        requisition's category who have not quoted yet, else demo vendors made for it), each with
        its own prices, Incoterm, LC, lead time and port; then the requisition's quotations.
        One of them is cheaper than the vendors' own quotations, landed too (the lowest offer)"""
        self.ensure_one()
        if not self.env.company.vb_demo_mode:
            raise UserError(self.env._("Demo Quotations needs the demo mode (Settings > Procurement)."))
        if self.state not in ('approved', 'reopened'):
            raise UserError(self.env._("Demo quotations are made for a requisition open for quotations."))
        if not self.product_line_ids:
            raise UserError(self.env._("The requisition has no products to quote for."))
        vendors = self._vb_demo_vendors(DEMO_QUOTATION_COUNT)
        # the cheaper one from abroad when there is one: no VAT on top of its price
        country = self.env.company.country_id
        abroad = [i for i, v in enumerate(vendors) if v.country_id and v.country_id != country]
        low_index = random.choice(abroad or range(len(vendors)))
        prices = {line: self._vb_demo_prices(line, len(vendors), low_index) for line in self.product_line_ids}
        orders = self.env['purchase.order']
        for index, vendor in enumerate(vendors):
            orders |= self._vb_make_demo_quotation(
                vendor, {line: line_prices[index] for line, line_prices in prices.items()}, index,
                low=index == low_index)
        self.message_post(body=Markup('%s<ul>%s</ul>') % (
            self.env._("%s demo quotations made (demo mode):", len(orders)),
            Markup().join(Markup('<li>%s, %s</li>') % (o.name, o.partner_id.name) for o in orders)))
        return self.action_view_all_rfq()

    def _vb_demo_vendors(self, count):
        """Vendors of the requisition's category without a quotation on it yet, those with a price
        for its products first, completed with demo vendors made for it"""
        quoted = self.env['purchase.order'].sudo().search(
            [('rfp_id', '=', self.id), ('state', '!=', 'cancel')]).partner_id.commercial_partner_id
        domain = [('supplier_rank', '>', 0), ('parent_id', '=', False), ('id', 'not in', quoted.ids)]
        if self.product_category_id:
            domain.append(('product_category_id', 'parent_of', self.product_category_id.id))
        candidates = self.env['res.partner'].sudo().search(domain)
        # those selling these products first (their price list), then the others of the category
        sellers = self.product_line_ids.product_id.seller_ids.partner_id.commercial_partner_id
        first, others = candidates & sellers, candidates - sellers
        picked = random.sample(first.ids, min(count, len(first)))
        picked += random.sample(others.ids, min(count - len(picked), len(others)))
        vendors = candidates.browse(picked)
        countries = list(DEMO_VENDOR_COUNTRIES)
        while len(vendors) < count:
            vendors |= self._vb_make_demo_vendor(countries[len(vendors) % len(countries)])
        return vendors

    def _vb_make_demo_vendor(self, country_code):
        """A fictitious supplier of that country (the registration demo's names), in the
        requisition's category; abroad it quotes in USD"""
        demo = DEMO_SUPPLIERS.get(country_code) or DEMO_SUPPLIERS['BD']
        Partner = self.env['res.partner'].sudo()
        taken = set(Partner.search([('supplier_rank', '>', 0)]).mapped('name'))
        names = [f'{place} {trade}' for place in demo['places'] for trade in demo['trades']]
        free = [name for name in names if name not in taken] or names
        area, city = random.choice(demo['areas'])
        country = self.env['res.country'].search([('code', '=', country_code)], limit=1)
        name = random.choice(free)
        vendor = Partner.create({
            'name': name,
            'is_company': True,
            'supplier_rank': 1,
            'street': demo['street'].format(n=random.randint(1, 120), area=area),
            'city': city,
            'country_id': country.id,
            'email': 'sales@%s.example.com' % ''.join(c for c in name.split()[0].lower() if c.isalnum()),
            'product_category_id': self.product_category_id.id,
            'comment': self.env._("Demo vendor, made by Demo Quotations on %s.", self.rfp_number),
        })
        if country != self.env.company.country_id:
            usd = self.env.ref('base.USD', raise_if_not_found=False)
            if usd:
                vendor.with_company(self.env.company).property_purchase_currency_id = usd
        return vendor

    def _vb_demo_quoted_prices(self, line, demo):
        """The unit prices quoted on the requisition for that line's product, by the demo quotations
        or by the vendors themselves (sent, not cancelled): per the line's unit, in the company's
        currency at today's rate"""
        company = self.env.company
        today = fields.Date.context_today(self)
        uom = line.product_uom or line.product_id.uom_id
        orders = self.env['purchase.order'].sudo().search([
            ('rfp_id', '=', self.id), ('state', '!=', 'cancel'),
            ('vb_vendor_confirmed', '=', True), ('vb_is_demo', '=', demo)])
        return [
            quoted.currency_id._convert(
                quoted.uom_id._compute_price(quoted.price_unit_discounted, uom),
                company.currency_id, company, today, round=False)
            for quoted in orders.order_line
            if quoted.product_id == line.product_id and not quoted.vb_charge_type
            and quoted.price_unit_discounted > 0 and quoted.uom_id._has_common_reference(uom)
        ]

    def _vb_demo_reference_price(self, line):
        """The unit price the demo quotations stay close to, per the line's unit, in the company's
        currency: the vendors' own quotation on the requisition (the lowest of several), else the
        product's cost, else 1,200 USD (per ton for a product bought by weight)"""
        quoted = self._vb_demo_quoted_prices(line, demo=False)
        if quoted:
            return min(quoted)
        company = self.env.company
        product = line.product_id.with_company(company)
        uom = line.product_uom or product.uom_id
        if product.standard_price > 0 and product.uom_id._has_common_reference(uom):
            return product.uom_id._compute_price(product.standard_price, uom)
        amount = DEMO_FALLBACK_PRICE_USD
        ton = self.env.ref('uom.product_uom_ton')
        if ton._has_common_reference(uom):
            amount = ton._compute_price(amount, uom)
        return self.env.ref('base.USD')._convert(
            amount, company.currency_id, company, fields.Date.context_today(self), round=False)

    def _vb_demo_prices(self, line, count, low_index):
        """That many different unit prices for the line, random within 4 % of its reference price (per
        the line's unit, in the company's currency), other than those of the demo quotations made
        before; the one at low_index is below the reference"""
        reference = self._vb_demo_reference_price(line)
        taken = {round((price / reference - 1) * 1000) for price in self._vb_demo_quoted_prices(line, demo=True)}
        # after many clicks every step is taken: start again
        low = random.choice([o for o in DEMO_LOW_OFFSETS if o not in taken] or DEMO_LOW_OFFSETS)
        others = [o for o in DEMO_PRICE_OFFSETS if o not in taken and o != low]
        if len(others) < count - 1:
            others = [o for o in DEMO_PRICE_OFFSETS if o != low]
        offsets = random.sample(others, count - 1)
        offsets.insert(low_index, low)
        return [reference * (1 + offset / 1000) for offset in offsets]

    def _vb_make_demo_quotation(self, vendor, prices, index, low=False):
        """One vendor's quotation, as the portal makes it (lines, charges, version, sent), at these
        prices per requisition line (in the company's currency); low: the cheaper one, delivered"""
        Order = self.env['purchase.order'].sudo()
        company = self.env.company
        today = fields.Date.context_today(self)
        currency = Order._vendor_quotation_currencies(vendor)[1]
        abroad = bool(vendor.country_id) and vendor.country_id != company.country_id
        lead_time = random.choice((21, 30, 35, 45, 60))
        date_planned = today + timedelta(days=lead_time)
        if self.required_date and date_planned > self.required_date:
            # never later than the requisition's required date (as on the portal)
            date_planned = max(self.required_date, today)
            lead_time = (date_planned - today).days
        if abroad:
            # the cheaper one with the freight in its price, else it would not be the lowest landed
            incoterm = random.choice(('CFR', 'CIF', 'CFR') if low else ('CFR', 'CIF', 'FOB', 'CFR'))
            lc_type = random.choice(('sight', 'usance', 'usance'))
            terms = {'lc_type': lc_type, 'lc_tenor_days': random.choice((90, 120, 180)) if lc_type == 'usance' else 0}
            port = random.choice(DEMO_PORTS.get(vendor.country_id.code) or ['Port of origin'])
        else:
            incoterm = 'DAP' if low else random.choice(('EXW', 'DAP'))
            term = self.env['account.payment.term'].search(
                [('company_id', 'in', (False, company.id))], order='sequence, id')
            terms = {'payment_term_id': random.choice(term.ids)} if term else {}
            port = False
        incoterm_rec = self.env['account.incoterms'].search([('code', '=', incoterm)], limit=1)
        order = Order.create({
            'rfp_id': self.id,
            'partner_id': vendor.id,
            'user_id': self.review_by.id or False,
            'currency_id': currency.id,
            'incoterm_id': incoterm_rec.id,
            'date_planned': date_planned,
            'warrenty_period': random.choice((0, 6, 12)),
            'vb_lead_time_days': lead_time,
            'vb_offer_validity': today + timedelta(days=random.choice((15, 30, 45))),
            'vb_mill': '%s Mill No. %s' % (vendor.name.split()[0], random.randint(1, 4)),
            'vb_port_of_loading': port,
            'note': self.env._("Prices firm for the offer's validity. Shipment within %s days of the LC "
                               "or order.", lead_time),
            'vb_vendor_confirmed': False,
            'vb_is_demo': True,
            **terms,
        })
        order._vb_follow_reviewers()
        lines = []
        for line in self.product_line_ids:
            uom = line.product_uom or line.product_id.uom_id
            price = company.currency_id._convert(prices[line], currency, company, today, round=False)
            # more decimals for a small price (USD per kg): rounding never makes two prices the same
            digits = max(currency.decimal_places, math.ceil(-math.log10(price * 0.0005)))
            price = float_round(price, precision_digits=digits)
            lines.append(Command.create({
                'product_id': line.product_id.id,
                'product_qty': line.product_qty,
                'uom_id': uom.id,
                'name': line.description or line.product_id.display_name,
                'price_unit': price,
                'date_planned': date_planned,
                'vb_vendor_spec': DEMO_SPECS[index % len(DEMO_SPECS)] or False,
            }))
        order.order_line = lines
        if order._is_import():
            order.order_line.tax_ids = [Command.clear()]
        if incoterm == 'FOB':
            # an FOB price: the vendor adds the sea freight as a charge
            order.order_line = [Command.create({
                'product_id': self.env.ref('VendorBid.product_quotation_charge').id,
                'name': self.env._("Sea freight to Chattogram"),
                'product_qty': 1,
                'price_unit': currency.round(order.amount_untaxed * 0.04),
                'vb_charge_type': 'freight',
                'tax_ids': [Command.clear()],
                'date_planned': date_planned,
            })]
        order._vb_new_version()
        # sent for review as from the portal, without the reviewer's email (a demo)
        order.with_context(vb_demo_no_mail=True)._vb_vendor_confirm()
        order.message_post(body=self.env._("Demo quotation (demo mode), made by %s.", self.env.user.name))
        return order
