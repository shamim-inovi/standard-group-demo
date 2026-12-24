from odoo import fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    sg_shipped_date = fields.Date(string='Shipped On', copy=False, readonly=True,
                                  help="Given by the supplier on the portal (Mark as Shipped)")


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    def _sg_shipments(self):
        """The order's Shipment on Board transfers (an import's first step), cancelled ones aside"""
        self.ensure_one()
        ship = self.env.ref('standard_group_demo.pkg_picking_type_import_ship', raise_if_not_found=False)
        return self.sudo().picking_ids.filtered(lambda p: ship and p.picking_type_id == ship and p.state != 'cancel')

    def _sg_to_ship(self):
        return self._sg_shipments().filtered(lambda p: p.state != 'done')

    def _sg_ship_refusal(self):
        """Why the supplier cannot mark the order as shipped yet, or False"""
        self.ensure_one()
        order = self.sudo()
        if order.state != 'purchase' or not order._sg_to_ship():
            return self.env._("There is nothing to ship on this order.")
        if order.lc_type and not order.import_lc_ids.filtered(
                lambda lc: lc.state in ('opened', 'docs_received', 'accepted', 'paid')):
            return self.env._("Ship once our LC is opened: you will see it here.")
        return False

    def _sg_arrived_quantities(self):
        """An import's goods at the factory: per order line, the quantity through the Gate Entry"""
        self.ensure_one()
        gate = self.env.ref('standard_group_demo.pkg_picking_type_import_gate', raise_if_not_found=False)
        arrived = {}
        for line in self.sudo().order_line:
            moves = line.move_ids.filtered(lambda m: m.picking_id in self._sg_shipments())
            arrived[line] = sum(
                move.uom_id._compute_quantity(move.quantity, line.uom_id)
                for move in moves.browse(moves._rollup_move_dests())
                if gate and move.picking_type_id == gate and move.state == 'done')
        return arrived

    def _sg_supplier_shipped(self, date, note, partner):
        """The supplier's Mark as Shipped (portal): the Shipment on Board validated in full, the
        LC's Actual Shipment Date set, the buyer told"""
        self.ensure_one()
        order = self.sudo().with_company(self.sudo().company_id)
        refusal = order._sg_ship_refusal()
        if refusal:
            raise UserError(refusal)
        if not date or date > fields.Date.context_today(self):
            raise UserError(self.env._("Give the date the goods were shipped, not later than today."))
        lcs = order.import_lc_ids.filtered(lambda lc: lc.state != 'cancelled')
        lcs.filtered(lambda lc: not lc.actual_shipment_date).actual_shipment_date = date
        pickings = order._sg_to_ship()
        for picking in pickings:
            if picking.state == 'draft':
                picking.action_confirm()
            for move in picking.move_ids.filtered(lambda m: m.state not in ('done', 'cancel')):
                move.quantity = move.product_uom_qty
                move.picked = True
            picking.sg_shipped_date = date
            picking.button_validate()
            if picking.state != 'done':
                raise UserError(self.env._("The shipment could not be recorded: please write to us in the messages."))
        body = self.env._("%(supplier)s marked the order as shipped on %(date)s (%(transfers)s).", supplier=partner.name,
                          date=fields.Date.to_string(date), transfers=', '.join(pickings.mapped('name')))
        if note:
            body += ' ' + self.env._("Note: %s", note)
        late = lcs.filtered(lambda lc: lc.latest_shipment_date and date > lc.latest_shipment_date)
        if late:
            body += ' ' + self.env._("Later than the LC's latest shipment date, %s.",
                                     fields.Date.to_string(late[0].latest_shipment_date))
        order.message_post(body=body, author_id=partner.id, partner_ids=order.user_id.partner_id.ids,
                           subtype_xmlid='mail.mt_note')
