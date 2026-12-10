from odoo.http import request, route

from odoo.addons.VendorBid.controllers.portal import SuppliesPortal


class SgSuppliesPortal(SuppliesPortal):

    @route()
    def supplies_portal_rfp(self, rfp_number, **kw):
        """The vendor's claim tolerance % quoted with its quotation (standardmh_purchase_claim's
        setting), passed in the context to the PO VendorBid creates"""
        if request.httprequest.method == 'POST' and request.env.company.sudo().claim_tolerance_quoted:
            tolerance = request.env['purchase.order']._sg_quoted_claim_tolerance(kw.get('claim_tolerance'))
            if tolerance is not None:
                request.update_context(sg_quoted_claim_tolerance=tolerance)
        return super().supplies_portal_rfp(rfp_number, **kw)
