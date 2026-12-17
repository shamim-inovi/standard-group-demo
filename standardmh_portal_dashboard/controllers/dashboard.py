from collections import defaultdict
from datetime import date, datetime, time

from dateutil.relativedelta import relativedelta

from odoo import fields, http
from odoo.http import request
from odoo.tools.translate import _

# the periods of the filter: (key, label)
PERIODS = [
    ('this_month', 'This month'),
    ('last_month', 'Last month'),
    ('this_quarter', 'This quarter'),
    ('this_year', 'This year'),
    ('last_12', 'Last 12 months'),
    ('all', 'All time'),
    ('custom', 'Custom'),
]
VIEWS = [('all', 'Supplier and customer'), ('supplier', 'As a supplier'), ('customer', 'As a customer')]
PAID_PAYMENT_STATES = ('paid', 'reconciled')


class PortalDashboard(http.Controller):
    """/my/dashboard: all of the portal user's numbers with the company (its commercial partner),
    for a period. Read as superuser, always limited to the user's commercial partner."""

    # ---- the period -----------------------------------------------------------------------------
    @staticmethod
    def _period(period, date_from, date_to):
        """(start, end) dates of the period, both included; None for no bound"""
        today = fields.Date.context_today(request.env.user)
        if period == 'this_month':
            return today.replace(day=1), today
        if period == 'last_month':
            start = today.replace(day=1) - relativedelta(months=1)
            return start, today.replace(day=1) - relativedelta(days=1)
        if period == 'this_quarter':
            return date(today.year, 3 * ((today.month - 1) // 3) + 1, 1), today
        if period == 'this_year':
            return date(today.year, 1, 1), today
        if period == 'last_12':
            return today.replace(day=1) - relativedelta(months=11), today
        if period == 'custom':
            start = fields.Date.to_date(date_from) if date_from else None
            end = fields.Date.to_date(date_to) if date_to else None
            return start, end
        return None, None

    @staticmethod
    def _date_domain(fname, start, end, is_datetime=False):
        domain = []
        if start:
            domain.append((fname, '>=', datetime.combine(start, time.min) if is_datetime else start))
        if end:
            domain.append((fname, '<=', datetime.combine(end, time.max) if is_datetime else end))
        return domain

    # ---- sums -----------------------------------------------------------------------------------
    @staticmethod
    def _by_currency(records, amount_field, currency_field='currency_id'):
        """[(amount, currency)] of the records, one per currency (the largest first); a refund
        (credit note) counts negative"""
        sums = defaultdict(float)
        for record in records:
            sign = -1 if getattr(record, 'move_type', '').endswith('refund') else 1
            sums[record[currency_field]] += sign * record[amount_field]
        return sorted(((amount, currency) for currency, amount in sums.items() if currency),
                      key=lambda item: -abs(item[0]))

    @staticmethod
    def _card(title, icon, amounts=None, count=None, details=(), url=None, tone='primary'):
        return {'title': title, 'icon': icon, 'amounts': amounts or [], 'count': count,
                'details': [d for d in details if d], 'url': url, 'tone': tone}

    # ---- the supplier's numbers -----------------------------------------------------------------
    def _supplier_cards(self, partner, start, end):
        env = request.env
        PO = env['purchase.order'].sudo()
        vendor = [('partner_id', 'child_of', partner.id)]
        cards = []
        if 'supplies.rfp' in env:
            from odoo.addons.VendorBid.utils.controller_utils import get_rfp_general_search_domain
            open_rfps = env['supplies.rfp'].sudo().search_count(get_rfp_general_search_domain(env))
            quotes = PO.search(vendor + [('rfp_id', '!=', False)]
                               + self._date_domain('create_date', start, end, is_datetime=True))
            sent = quotes.filtered('vb_vendor_confirmed')
            cards.append(self._card(
                _('Requisitions & quotations'), 'article', count=len(sent), details=[
                    _('%s requisition(s) open for you', open_rfps),
                    _('%s quotation(s) sent, %s draft(s)', len(sent), len(quotes - sent)),
                    _('%s recommended, %s accepted', len(sent.filtered('recommended')),
                      len(sent.filtered(lambda q: q.state == 'purchase'))),
                ], url='/my/supplies/rfq', tone='info'))
        orders = PO.search(vendor + [('state', '=', 'purchase')]
                           + self._date_domain('date_approve', start, end, is_datetime=True))
        waiting = orders.filtered(lambda o: o.invoice_status == 'to invoice')
        cards.append(self._card(
            _('Purchase orders'), 'shopping_cart', self._by_currency(orders, 'amount_total'), len(orders), [
                _('%s order(s) confirmed', len(orders)),
                _('%s waiting for a bill', len(waiting)) if waiting else '',
                _('%s fully received', len(orders.filtered(lambda o: o.receipt_status == 'full')))
                if 'receipt_status' in PO._fields else '',
            ], url='/my/purchase', tone='primary'))
        bills = env['account.move'].sudo().search(
            [('partner_id', 'child_of', partner.id), ('move_type', 'in', ('in_invoice', 'in_refund')),
             ('state', '=', 'posted')] + self._date_domain('invoice_date', start, end))
        cards += self._move_cards(bills, _('Bills'), '/my/invoices?filterby=bills')
        payments = env['account.payment'].sudo().search(
            [('partner_id', 'child_of', partner.id), ('payment_type', '=', 'outbound'),
             ('state', 'in', PAID_PAYMENT_STATES)] + self._date_domain('date', start, end))
        cards.append(self._card(_('Payments to you'), 'payments', self._by_currency(payments, 'amount'),
                                len(payments), [_('%s payment(s)', len(payments))], tone='success'))
        if 'purchase.supplier.pi' in env:
            pis = env['purchase.supplier.pi'].sudo().search(
                [('partner_id', 'child_of', partner.id), ('state', '!=', 'superseded')]
                + self._date_domain('pi_date', start, end))
            amend = pis.filtered(lambda p: p.state == 'amendment_requested')
            cards.append(self._card(_('Proforma invoices'), 'description', self._by_currency(pis, 'amount'), len(pis), [
                _('%s accepted', len(pis.filtered(lambda p: p.state == 'accepted'))),
                _('%s awaiting our review', len(pis.filtered(lambda p: p.state == 'submitted'))),
                _('%s amendment(s) requested', len(amend)) if amend else '',
            ], url='/my/purchase', tone='warning' if amend else 'info'))
        if 'purchase.import.lc' in env:
            lcs = env['purchase.import.lc'].sudo().search(
                [('partner_id', 'child_of', partner.id), ('state', '!=', 'cancelled')]
                + self._date_domain('create_date', start, end, is_datetime=True))
            labels = dict(env['purchase.import.lc']._fields['state']._description_selection(env))
            states = defaultdict(int)
            for lc in lcs:
                states[lc.state] += 1
            cards.append(self._card(_('Import LCs'), 'account_balance', self._by_currency(lcs, 'amount'), len(lcs), [
                ', '.join('%s %s' % (n, labels.get(s, s)) for s, n in states.items()),
            ], tone='info'))
        if 'purchase.supplier.claim' in env:
            claims = env['purchase.supplier.claim'].sudo().search(
                [('partner_id', 'child_of', partner.id), ('state', 'not in', ('draft', 'cancelled'))]
                + self._date_domain('date', start, end))
            open_claims = claims.filtered(lambda c: c.state in ('submitted', 'supplier_replied'))
            cards.append(self._card(_('Claims'), 'flag', self._by_currency(claims, 'amount_claimable'), len(claims), [
                _('%s open (your reply awaited or under review)', len(open_claims)) if open_claims else _('None open'),
                _('%s settled', len(claims.filtered(lambda c: c.state == 'settled'))),
            ], tone='warning' if open_claims else 'success'))
        return cards

    # ---- the customer's numbers -----------------------------------------------------------------
    def _customer_cards(self, partner, start, end):
        env = request.env
        SO = env['sale.order'].sudo()
        customer = [('partner_id', 'child_of', partner.id)]
        quotes = SO.search(customer + [('state', 'in', ('draft', 'sent'))]
                           + self._date_domain('date_order', start, end, is_datetime=True))
        orders = SO.search(customer + [('state', '=', 'sale')]
                           + self._date_domain('date_order', start, end, is_datetime=True))
        cards = [
            self._card(_('Quotations'), 'article', self._by_currency(quotes, 'amount_total'), len(quotes),
                       [_('%s quotation(s) to review', len(quotes.filtered(lambda q: q.state == 'sent')))],
                       url='/my/quotes', tone='info'),
            self._card(_('Sales orders'), 'shopping_bag', self._by_currency(orders, 'amount_total'), len(orders), [
                _('%s order(s)', len(orders)),
                _('%s fully delivered', len(orders.filtered(lambda o: o.delivery_status == 'full')))
                if 'delivery_status' in SO._fields else '',
            ], url='/my/orders', tone='primary'),
        ]
        invoices = env['account.move'].sudo().search(
            [('partner_id', 'child_of', partner.id), ('move_type', 'in', ('out_invoice', 'out_refund')),
             ('state', '=', 'posted')] + self._date_domain('invoice_date', start, end))
        cards += self._move_cards(invoices, _('Invoices'), '/my/invoices?filterby=invoices')
        payments = env['account.payment'].sudo().search(
            [('partner_id', 'child_of', partner.id), ('payment_type', '=', 'inbound'),
             ('state', 'in', PAID_PAYMENT_STATES)] + self._date_domain('date', start, end))
        cards.append(self._card(_('Your payments'), 'payments', self._by_currency(payments, 'amount'),
                                len(payments), [_('%s payment(s)', len(payments))], tone='success'))
        return cards

    def _move_cards(self, moves, title, url):
        """Bills or invoices: the total, and what is still due (overdue in red)"""
        today = fields.Date.context_today(request.env.user)
        due = moves.filtered(lambda m: m.amount_residual > 0 and m.payment_state not in ('paid', 'in_payment', 'reversed'))
        overdue = due.filtered(lambda m: m.invoice_date_due and m.invoice_date_due < today)
        return [
            self._card(title, 'receipt_long', self._by_currency(moves, 'amount_total'), len(moves),
                       [_('%s paid', len(moves - due))], url=url, tone='primary'),
            self._card(_('%s: still due', title), 'hourglass_top', self._by_currency(due, 'amount_residual'), len(due), [
                _('%s overdue', len(overdue)) if overdue else _('Nothing overdue'),
            ], url=url, tone='danger' if overdue else 'warning' if due else 'success'),
        ]

    # ---- the monthly chart ----------------------------------------------------------------------
    def _monthly(self, partner, start, end, side):
        """Month by month (12 at most): ordered, billed / invoiced, paid, in one currency (the
        partner's purchase currency for a supplier, else the company's), at today's rate"""
        env = request.env
        company = env.company
        today = fields.Date.context_today(env.user)
        last = (end or today).replace(day=1)
        first = max((start or last - relativedelta(months=11)).replace(day=1), last - relativedelta(months=11))
        months = []
        month = first
        while month <= last:
            months.append(month)
            month += relativedelta(months=1)
        currency = (partner.with_company(company).property_purchase_currency_id if side == 'supplier' else False) \
            or company.currency_id
        if side == 'supplier':
            orders = env['purchase.order'].sudo().search(
                [('partner_id', 'child_of', partner.id), ('state', '=', 'purchase'),
                 ('date_approve', '>=', datetime.combine(first, time.min))])
            ordered = [(o.date_approve.date(), o.amount_total, o.currency_id) for o in orders]
            move_types, payment_type = ('in_invoice', 'in_refund'), 'outbound'
        else:
            orders = env['sale.order'].sudo().search(
                [('partner_id', 'child_of', partner.id), ('state', '=', 'sale'),
                 ('date_order', '>=', datetime.combine(first, time.min))])
            ordered = [(o.date_order.date(), o.amount_total, o.currency_id) for o in orders]
            move_types, payment_type = ('out_invoice', 'out_refund'), 'inbound'
        moves = env['account.move'].sudo().search(
            [('partner_id', 'child_of', partner.id), ('move_type', 'in', move_types), ('state', '=', 'posted'),
             ('invoice_date', '>=', first)])
        billed = [(m.invoice_date, m.amount_total * (-1 if m.move_type.endswith('refund') else 1), m.currency_id)
                  for m in moves]
        payments = env['account.payment'].sudo().search(
            [('partner_id', 'child_of', partner.id), ('payment_type', '=', payment_type),
             ('state', 'in', PAID_PAYMENT_STATES), ('date', '>=', first)])
        paid = [(p.date, p.amount, p.currency_id) for p in payments]

        def per_month(items):
            totals = defaultdict(float)
            for day, amount, cur in items:
                if day and first <= day and day.replace(day=1) <= last:
                    totals[day.replace(day=1)] += cur._convert(amount, currency, company, today) if cur != currency else amount
            return [totals[m] for m in months]
        series = [per_month(ordered), per_month(billed), per_month(paid)]
        peak = max([v for s in series for v in s] + [0]) or 1
        rows = [{'month': m, 'values': [s[i] for s in series], 'widths': [round(100 * s[i] / peak, 1) for s in series]}
                for i, m in enumerate(months)]
        return {'rows': rows, 'currency': currency,
                'labels': [_('Ordered'), _('Billed') if side == 'supplier' else _('Invoiced'), _('Paid')]}

    @http.route(['/my/dashboard'], type='http', auth='user', website=True)
    def portal_my_dashboard(self, period='this_year', date_from=None, date_to=None, view='all', **kw):
        partner = request.env.user.partner_id.commercial_partner_id
        if period not in dict(PERIODS):
            period = 'this_year'
        if view not in dict(VIEWS):
            view = 'all'
        start, end = self._period(period, date_from, date_to)
        env = request.env
        is_supplier = partner.supplier_rank > 0 or bool(env['purchase.order'].sudo().search_count(
            [('partner_id', 'child_of', partner.id)], limit=1))
        is_customer = partner.customer_rank > 0 or bool(env['sale.order'].sudo().search_count(
            [('partner_id', 'child_of', partner.id)], limit=1))
        sections = []
        if is_supplier and view in ('all', 'supplier'):
            sections.append({'key': 'supplier', 'title': _('As a supplier'),
                             'cards': self._supplier_cards(partner, start, end),
                             'monthly': self._monthly(partner, start, end, 'supplier')})
        if is_customer and view in ('all', 'customer'):
            sections.append({'key': 'customer', 'title': _('As a customer'),
                             'cards': self._customer_cards(partner, start, end),
                             'monthly': self._monthly(partner, start, end, 'customer')})
        return request.render('standardmh_portal_dashboard.portal_my_dashboard', {
            'page_name': 'dashboard',
            'partner': partner,
            'sections': sections,
            'periods': PERIODS,
            'period': period,
            'views': VIEWS if is_supplier and is_customer else [],
            'view': view,
            'date_start': start,
            'date_end': end,
            'date_from': date_from or (start and fields.Date.to_string(start)) or '',
            'date_to': date_to or (end and fields.Date.to_string(end)) or '',
        })
