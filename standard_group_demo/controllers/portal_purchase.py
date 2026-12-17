from odoo import http
from odoo.tools.translate import _

from odoo.addons.purchase.controllers.portal import CustomerPortal


class SgPurchasePortal(CustomerPortal):
    """The supplier's Purchase Orders list (/my/purchase): Filter By its bill status too (the
    filters sort by key: All, the bill statuses, Cancelled, Purchase Order)"""

    @http.route()
    def portal_my_purchase_orders(self, page=1, date_begin=None, date_end=None, sortby=None, filterby=None, **kw):
        return self._render_portal(
            "purchase.portal_my_purchase_orders",
            page, date_begin, date_end, sortby, filterby,
            [],
            {
                'all': {'label': _('All'), 'domain': [('state', 'in', ['purchase', 'cancel'])]},
                'bill_1_waiting': {'label': _('Waiting for Bill'),
                                   'domain': [('state', '=', 'purchase'), ('invoice_status', '=', 'to invoice')]},
                'bill_2_billed': {'label': _('Fully Billed'),
                                  'domain': [('state', '=', 'purchase'), ('invoice_status', '=', 'invoiced')]},
                'bill_3_nothing': {'label': _('Nothing to Bill'),
                                   'domain': [('state', '=', 'purchase'), ('invoice_status', '=', 'no')]},
                'purchase': {'label': _('Purchase Order'), 'domain': [('state', '=', 'purchase')]},
                'cancel': {'label': _('Cancelled'), 'domain': [('state', '=', 'cancel')]},
            },
            'all',
            "/my/purchase",
            'my_purchases_history',
            'purchase',
            'orders'
        )
