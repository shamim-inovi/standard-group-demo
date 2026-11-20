from odoo import fields, models


class PortalEntry(models.Model):
    """Odoo 20 builds the portal home cards from portal.entry records. VendorBid's cards are
    for suppliers (portal users) or for requesters (portal users in the Requester group): show
    each card only to its audience, as the Odoo 18 portal template did."""
    _inherit = 'portal.entry'

    vendorbid_audience = fields.Selection(
        [('supplier', 'Suppliers'), ('requester', 'Requesters')],
        string='VendorBid Audience',
    )

    def _filter_visible_portal_cards(self):
        visible = super()._filter_visible_portal_cards()
        user = self.env.user
        is_portal = user.has_group('base.group_portal')
        is_requester = user.has_group('VendorBid.group_supplies_requester')
        # a vendor, not any portal user (customers have portal access too)
        is_supplier = user.partner_id.commercial_partner_id.supplier_rank > 0
        allowed = {
            'supplier': is_portal and is_supplier and not is_requester,
            'requester': is_portal and is_requester,
        }
        visible = visible.filtered(
            lambda entry: not entry.vendorbid_audience or allowed[entry.vendorbid_audience]
        )
        return visible
