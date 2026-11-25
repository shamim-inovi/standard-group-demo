from collections import defaultdict

from markupsafe import Markup

from odoo import fields, models


class StockMove(models.Model):
    _inherit = 'stock.move'

    bond_balance = fields.Char(
        string='Bond License', compute='_compute_bond_balance', compute_sudo=True,
        help="The bond license item this product is deducted from, and its balance")

    def _compute_bond_balance(self):
        Line = self.env['bond.license.line']
        for move in self:
            line = False
            if move.product_id and move.company_id:
                deduction = self.env['bond.license.deduction'].sudo().search([('move_id', '=', move.id)], limit=1) \
                    if isinstance(move.id, int) else False
                line = deduction.line_id if deduction else Line._find_for_product(
                    move.product_id, fields.Date.to_date(move.date or fields.Datetime.now()), move.company_id)[0]
            move.bond_balance = line._balance_label() if line else False

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        (moves | self).exists().filtered(lambda m: m.state == 'done')._bond_deduct()
        return moves

    def _bond_is_receipt(self):
        """Received from outside into stock, against a purchase order"""
        self.ensure_one()
        return bool(self.purchase_line_id) and self.location_dest_usage == 'internal' \
            and self.location_usage not in ('internal', 'transit')

    def _bond_is_vendor_return(self):
        """Sent back from stock to the vendor, for a purchase"""
        self.ensure_one()
        return self.location_usage == 'internal' and self.location_dest_usage == 'supplier' \
            and bool(self.purchase_line_id or self.origin_returned_move_id.purchase_line_id)

    def _bond_deduct(self):
        """Deduct the done receipts from the bond license (vendor returns give it back): once per
        move. A licensed product without an active license on the date: a warning and an activity,
        the receipt goes through."""
        Deduction = self.env['bond.license.deduction'].sudo()
        Line = self.env['bond.license.line']
        done = set(Deduction.search([('move_id', 'in', self.ids)]).move_id.ids)
        vals_list = []
        no_license = defaultdict(list)
        overlaps = defaultdict(list)
        for move in self:
            if move.id in done or not move.product_id or move.uom_id.is_zero(move.quantity):
                continue
            if move._bond_is_receipt():
                sign, kind = 1, 'receipt'
            elif move._bond_is_vendor_return():
                sign, kind = -1, 'return'
            else:
                continue
            date = fields.Date.context_today(move, move.date)
            line = False
            if kind == 'return':
                # back to the item the goods were deducted from
                line = Deduction.search([('move_id', '=', move.origin_returned_move_id.id)], limit=1).line_id \
                    if move.origin_returned_move_id else False
            if not line:
                line, others = Line._find_for_product(move.product_id, date, move.company_id)
                if others:
                    overlaps[move.picking_id].append((move, line, others))
            if not line:
                if Line._is_licensed(move.product_id, move.company_id):
                    no_license[move.picking_id].append(move)
                continue
            product_uom = move.product_id.uom_id
            qty_product = move.uom_id._compute_quantity(move.quantity, product_uom, round=False)
            purchase_line = move.purchase_line_id or move.origin_returned_move_id.purchase_line_id
            vals_list.append({
                'line_id': line.id,
                'date': date,
                'type': kind,
                'product_id': move.product_id.id,
                'qty': sign * line._to_license_uom(qty_product, product_uom),
                'qty_product_uom': sign * qty_product,
                'product_uom_id': product_uom.id,
                'move_id': move.id,
                'picking_id': move.picking_id.id,
                'purchase_id': purchase_line.order_id.id,
            })
            done.add(move.id)
        if vals_list:
            Deduction.create(vals_list)
        for picking, items in overlaps.items():
            picking._bond_post(Markup("<br/>").join(
                self.env._("%(product)s: deducted from %(license)s, which ends first; also covered by %(others)s.",
                           product=move.product_id.display_name, license=line.license_id.name,
                           others=", ".join(others.license_id.mapped('name')))
                for move, line, others in items))
        for picking, moves in no_license.items():
            names = ", ".join(m.product_id.display_name for m in moves)
            message = self.env._("No active bond license covers %(products)s on %(date)s: this receipt is not "
                                 "deducted from any license.", products=names,
                                 date=fields.Date.context_today(moves[0], moves[0].date))
            picking._bond_post(message)
            if picking:
                picking.sudo().activity_schedule(
                    'mail.mail_activity_data_warning', summary=self.env._("Receipt without bond license"),
                    note=message, user_id=picking.company_id._bond_responsible_user().id)


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def _bond_post(self, body):
        if self:
            self.sudo().message_post(body=body, message_type='comment', subtype_xmlid='mail.mt_note')
