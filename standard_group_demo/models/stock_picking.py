from odoo import fields, models


def _qty(value):
    """500.0 -> '500', 1234.5 -> '1,234.5'"""
    return '{:,.3f}'.format(value).rstrip('0').rstrip('.')


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    sg_documents_requested = fields.Boolean(copy=False)

    def _sg_schedule_document_uploads(self):
        """An Upload Document activity per document its operation type asks for (for the PO's
        Incoterm), for the PO's buyer (else whoever made the transfer), due the document's days
        after its reference date. Once per transfer, when its moves are confirmed (then it knows
        its order)."""
        if not self.env.ref('mail.mail_activity_data_upload_document', raise_if_not_found=False):
            return
        for picking in self.filtered(lambda p: p.state not in ('done', 'cancel') and not p.sg_documents_requested):
            order = picking._order_documents_order()
            documents = picking.picking_type_id.sudo()._sg_documents(order if order and order._name == 'purchase.order' else False)
            if not documents:
                continue
            picking.sg_documents_requested = True
            user = (order.user_id if order else False) or picking.user_id or self.env.user
            for document in documents:
                summary = self.env._("Upload: %s", document.name)
                if document.core:
                    summary = self.env._("Upload (C&F report): %s", document.name)
                elif document.optional:
                    summary = self.env._("Upload (optional): %s", document.name)
                picking.activity_schedule(
                    'mail.mail_activity_data_upload_document', summary=summary,
                    date_deadline=document._deadline(picking, order if order and order._name == 'purchase.order' else False),
                    user_id=user.id)

    def _action_done(self):
        """The Shipment on Board validated: the goods are shipped, the import LC's Actual
        Shipment Date (when not set yet, e.g. by the supplier's Bill of Lading)"""
        result = super()._action_done()
        ship_type = self.env.ref('standard_group_demo.pkg_picking_type_import_ship', raise_if_not_found=False)
        for picking in self.filtered(lambda p: ship_type and p.picking_type_id == ship_type and p.state == 'done'):
            lcs = picking.sudo().purchase_id.import_lc_ids.filtered(
                lambda lc: lc.state != 'cancelled' and not lc.actual_shipment_date)
            if lcs:
                lcs.actual_shipment_date = fields.Date.context_today(picking)
        return result

    def do_print_picking(self):
        """A receipt's Print button gives its Goods Receipt Note (the Picking Operations stay in
        the Print menu)"""
        if self and all(picking._grn_is_receipt() for picking in self):
            self.write({'printed': True})
            return self.env.ref('standard_group_demo.action_report_grn').report_action(self)
        return super().do_print_picking()

    def _grn_is_receipt(self):
        """Goods arrived at the factory: a receipt into the warehouse, or an import's Gate Entry
        (the Shipment on Board, to the ship, is not one)"""
        self.ensure_one()
        if self.picking_type_id == self.env.ref('standard_group_demo.pkg_picking_type_import_gate',
                                                raise_if_not_found=False):
            return True
        return self.picking_type_code == 'incoming' and self.location_dest_id.usage == 'internal'

    def _grn_purchase_order(self):
        """The receipt's PO; for a Gate Entry, the PO its move chain starts with"""
        self.ensure_one()
        if self.purchase_id:
            return self.purchase_id[:1]
        order = self._order_documents_order()
        return order if order._name == 'purchase.order' else self.env['purchase.order']

    def _grn_moves(self):
        """The receipt's moves and, for a Gate Entry, the import steps before them"""
        self.ensure_one()
        return self.env['stock.move'].browse(self.move_ids._rollup_move_origs())

    def _grn_lines(self):
        """The GRN's lines: per move, the ordered quantity (PO), the received one and its lots"""
        self.ensure_one()
        lines = []
        for move in self.move_ids.filtered(lambda m: m.state != 'cancel'):
            po_line = move.purchase_line_id or move._bond_purchase_line()
            lines.append({
                'move': move,
                'product': move.product_id,
                'description': move.description_picking if move.description_picking and
                move.description_picking != move.product_id.name else '',
                'hs_code': move.product_id.hs_code or '',
                'ordered': '%s %s' % (_qty(po_line.product_qty), po_line.uom_id.name) if po_line else '',
                'received': '%s %s' % (_qty(move.quantity), move.uom_id.name),
                'lots': [(l.lot_id.name, '%s %s' % (_qty(l.quantity), move.uom_id.name))
                         for l in move.move_line_ids.filtered('lot_id')],
            })
        return lines

    def _grn_bond_licenses(self):
        """The bond licenses this receipt was deducted from"""
        self.ensure_one()
        return self.env['bond.license.deduction'].sudo().search([('move_id', 'in', self._grn_moves().ids)]).license_id


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _action_confirm(self, merge=True, merge_into=False, create_proc=True):
        moves = super()._action_confirm(merge=merge, merge_into=merge_into, create_proc=create_proc)
        moves.picking_id._sg_schedule_document_uploads()
        return moves
