from odoo import api, models


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    @api.model
    def _sg_receipt_type(self, partner, company, picking_type):
        """A foreign supplier (country not the company's) receives by the import route (Shipment
        on Board, data/pkg_import_route_data.xml) instead of the warehouse's Receipts, a local one
        by the Receipts. Any other operation type chosen stays."""
        # sudo: the user may not see the main company's operation types (another company)
        import_type = self.env.ref('standard_group_demo.pkg_picking_type_import_ship', raise_if_not_found=False)
        if not import_type or not partner or import_type.sudo().company_id != company:
            return picking_type
        country = partner.commercial_partner_id.country_id
        foreign = bool(country) and country != company.country_id
        receipts = import_type.sudo().warehouse_id.in_type_id.with_env(self.env)
        if foreign and picking_type == receipts:
            return import_type
        if not foreign and picking_type == import_type:
            return receipts
        return picking_type

    def _sg_set_receipt_type(self):
        for order in self.filtered(lambda o: o.state in ('draft', 'sent')):
            picking_type = self._sg_receipt_type(order.partner_id, order.company_id, order.picking_type_id)
            if picking_type != order.picking_type_id:
                order.picking_type_id = picking_type

    def _bond_applies(self):
        """Standard Group: the bond license covers what is bought against an LC (LC Type, local or
        foreign supplier); a usual purchase is not deducted"""
        return super()._bond_applies() and bool(self.lc_type)

    @api.onchange('partner_id')
    def _onchange_partner_id_sg_import(self):
        for order in self:
            order.picking_type_id = self._sg_receipt_type(order.partner_id, order.company_id, order.picking_type_id)

    @api.model
    def _sg_quoted_claim_tolerance(self, value):
        """The tolerance % posted by the vendor's portal form, between 0 and 100, or None"""
        try:
            tolerance = float(value)
        except (TypeError, ValueError):
            return None
        return tolerance if 0 <= tolerance <= 100 else None

    @api.model_create_multi
    def create(self, vals_list):
        # the vendor's quoted claim tolerance (the portal's quotation, controllers/portal.py)
        tolerance = self.env.context.get('sg_quoted_claim_tolerance')
        if tolerance is not None:
            for vals in vals_list:
                if vals.get('rfp_id') and 'claim_tolerance' not in vals:
                    vals['claim_tolerance'] = tolerance
        orders = super().create(vals_list)
        # the operation type given (the form's, after the partner onchange) stays
        for order, vals in zip(orders, vals_list):
            if 'picking_type_id' not in vals:
                order._sg_set_receipt_type()
        return orders

    def write(self, vals):
        res = super().write(vals)
        # an operation type chosen by hand (an air shipment straight to the factory) stays
        if 'partner_id' in vals and 'picking_type_id' not in vals:
            self._sg_set_receipt_type()
        return res


class StockRule(models.Model):
    _inherit = 'stock.rule'

    def _make_po_get_domain(self, company_id, values, partner):
        """The replenishment of a foreign supplier's products joins its draft PO on the import
        route (operation type set by _prepare_purchase_order)"""
        domain = super()._make_po_get_domain(company_id, values, partner)
        picking_type = self.env['purchase.order']._sg_receipt_type(partner, company_id, self.picking_type_id)
        if picking_type == self.picking_type_id:
            return domain
        return tuple(('picking_type_id', '=', picking_type.id) if isinstance(term, tuple) and term[:2] == ('picking_type_id', '=')
                     else term for term in domain)

    def _prepare_purchase_order(self, company_id, origins, values):
        """A replenishment PO to a foreign supplier: on the import route"""
        vals = super()._prepare_purchase_order(company_id, origins, values)
        partner = self.env['res.partner'].browse(vals['partner_id'])
        picking_type = self.env['purchase.order']._sg_receipt_type(
            partner, company_id, self.env['stock.picking.type'].browse(vals.get('picking_type_id')))
        vals['picking_type_id'] = picking_type.id
        return vals
