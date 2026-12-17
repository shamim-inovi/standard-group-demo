import random
from datetime import timedelta

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from ..utils.demo_data import DEMO_PORTS, DEMO_SUPPLIERS

DEMO_QUOTATION_COUNT = 5
# a spread of offers around the reference price: one cheapest (L1), one dearest
DEMO_PRICE_FACTORS = (0.93, 0.97, 1.0, 1.04, 1.09)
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
        its own prices, Incoterm, LC, lead time and port; then the requisition's quotations"""
        self.ensure_one()
        if not self.env.company.vb_demo_mode:
            raise UserError(self.env._("Demo Quotations needs the demo mode (Settings > Procurement)."))
        if self.state not in ('approved', 'reopened'):
            raise UserError(self.env._("Demo quotations are made for a requisition open for quotations."))
        if not self.product_line_ids:
            raise UserError(self.env._("The requisition has no products to quote for."))
        vendors = self._vb_demo_vendors(DEMO_QUOTATION_COUNT)
        factors = list(DEMO_PRICE_FACTORS)
        random.shuffle(factors)
        orders = self.env['purchase.order']
        for index, vendor in enumerate(vendors):
            orders |= self._vb_make_demo_quotation(vendor, factors[index % len(factors)], index)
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

    def _vb_demo_reference_price(self, product, uom, vendor, currency):
        """The unit price (per that unit) a quotation starts from, in the quotation's currency:
        the vendor's own price list, else any vendor's, else the product's cost or price, else 100"""
        company = self.env.company
        today = fields.Date.context_today(self)
        sellers = product.seller_ids.filtered(lambda s: s.price)
        seller = sellers.filtered(lambda s: s.partner_id.commercial_partner_id == vendor)[:1] or sellers[:1]
        if seller:
            seller_uom = seller.uom_id or product.uom_id
            amount = seller_uom._compute_price(seller.price, uom) if seller_uom != uom else seller.price
            return seller.currency_id._convert(amount, currency, company, today)
        amount = product.standard_price or product.lst_price or 100.0
        if product.uom_id != uom:
            amount = product.uom_id._compute_price(amount, uom)
        return company.currency_id._convert(amount, currency, company, today)

    def _vb_make_demo_quotation(self, vendor, factor, index):
        """One vendor's quotation, as the portal makes it (lines, charges, version, sent)"""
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
            incoterm = random.choice(('CFR', 'CIF', 'FOB', 'CFR'))
            lc_type = random.choice(('sight', 'usance', 'usance'))
            terms = {'lc_type': lc_type, 'lc_tenor_days': random.choice((90, 120, 180)) if lc_type == 'usance' else 0}
            port = random.choice(DEMO_PORTS.get(vendor.country_id.code) or ['Port of origin'])
        else:
            incoterm = random.choice(('EXW', 'DAP'))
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
            reference = self._vb_demo_reference_price(line.product_id, uom, vendor, currency)
            price = currency.round(reference * factor * random.uniform(0.985, 1.015)) or 1.0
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
