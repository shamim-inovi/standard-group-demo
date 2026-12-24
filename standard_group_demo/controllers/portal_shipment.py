from odoo import fields, http
from odoo.exceptions import AccessError, MissingError, UserError
from odoo.http import request

from odoo.addons.standardmh_import_lc.controllers.portal import ImportLcPortal


class SgShipmentPortal(ImportLcPortal):
    """The supplier's PO page: Mark as Shipped"""

    @http.route('/my/purchase/<int:order_id>/shipped', type='http', auth='user', methods=['POST'], website=True)
    def portal_mark_shipped(self, order_id, access_token=None, **post):
        try:
            order = self._supplier_order(order_id, access_token)
        except (AccessError, MissingError):
            return request.redirect('/my')
        try:
            with request.env.cr.savepoint():
                order._sg_supplier_shipped(fields.Date.to_date(post.get('shipped_date') or False),
                                           (post.get('note') or '').strip(), request.env.user.partner_id)
        except (UserError, ValueError) as error:
            return self._back(order, 'sg_shipment', ship_error=str(error.args[0] if error.args else error))
        return self._back(order, 'sg_shipment', ship_success=1)
