from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import UserError

from .claim import OPEN_STATES


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    claim_ids = fields.One2many('purchase.supplier.claim', 'picking_id', string='Claims')
    claim_count = fields.Integer(compute='_compute_claim_count')
    claim_shortage_offered = fields.Boolean(
        compute='_compute_claim_offers',
        help="Goods short of the expected quantity beyond the PO's claim tolerance, not claimed yet")
    claim_quality_offered = fields.Boolean(
        compute='_compute_claim_offers', help="Failed quality checks on goods not claimed yet")

    @api.depends('claim_ids')
    def _compute_claim_count(self):
        for picking in self:
            picking.claim_count = len(picking.claim_ids)

    def _claim_purchase_order(self):
        """The purchase order of the transfer's goods (its moves, or the receipt its chain starts with)"""
        self.ensure_one()
        if self.purchase_id:
            return self.purchase_id
        moves = self.env['stock.move'].browse(self.move_ids._rollup_move_origs())
        return moves.purchase_line_id.order_id[:1]

    def _claim_shortage_lines(self):
        """The goods missing per product: what the transfer was closed without (validated without
        backorder: the done moves' demand above their quantity; cancelled moves or backorders)
        against what it received. A backorder still open may still come: not short yet."""
        self.ensure_one()
        if self.state != 'done':
            return []
        backorders = self.search([('backorder_id', '=', self.id)])
        if backorders.filtered(lambda p: p.state not in ('done', 'cancel')):
            return []
        expected, received = defaultdict(float), defaultdict(float)
        for move in self.move_ids | backorders.move_ids:
            to_product = lambda qty, m=move: m.uom_id._compute_quantity(qty, m.product_id.uom_id)  # noqa: E731
            if move.state == 'done':
                expected[move.product_id] += to_product(max(move.product_uom_qty, move.quantity))
                received[move.product_id] += to_product(move.quantity)
            elif move.state == 'cancel':
                expected[move.product_id] += to_product(move.product_uom_qty)
        return [{'product': product, 'qty_expected': qty, 'qty_received': received[product]}
                for product, qty in expected.items() if product.uom_id.compare(received[product], qty) < 0]

    def _claim_over_tolerance(self, lines, tolerance):
        return [line for line in lines if line['product'].uom_id.compare(
            line['qty_expected'] - line['qty_received'], line['qty_expected'] * tolerance / 100) > 0]

    def _claim_failed_checks(self):
        """Failed quality checks of the transfer whose goods are on no open claim"""
        self.ensure_one()
        if 'check_ids' not in self._fields:
            return self.env['quality.check']
        claimed = self.env['purchase.supplier.claim.line'].search(
            [('claim_state', 'in', OPEN_STATES + ('settled',)), ('claim_id.picking_id', '=', self.id)])
        return self.check_ids.filtered(
            lambda c: c.quality_state == 'fail' and not (c._claim_lot() and c._claim_lot() in claimed.lot_id)
            and not (not c._claim_lot() and c.product_id in claimed.product_id))

    @api.depends('state', 'claim_ids.state', 'claim_ids.line_ids.lot_id', 'move_ids.quantity')
    def _compute_claim_offers(self):
        for picking in self:
            order = picking._claim_purchase_order() if picking.id else False
            open_shortage = picking.claim_ids.filtered(
                lambda c: c.claim_type == 'shortage' and c.state != 'cancelled')
            picking.claim_shortage_offered = bool(order) and not open_shortage and bool(
                picking._claim_over_tolerance(picking._claim_shortage_lines(), order.claim_tolerance))
            picking.claim_quality_offered = bool(order) and bool(picking._claim_failed_checks())

    def action_create_shortage_claim(self):
        self.ensure_one()
        order = self._claim_purchase_order()
        lines = self._claim_over_tolerance(self._claim_shortage_lines(), order.claim_tolerance) if order else []
        if not lines:
            raise UserError(self.env._("No shortage above the tolerance (%s %%) on %s.",
                                       order.claim_tolerance if order else 0, self.name))
        claim = self.env['purchase.supplier.claim']._create_claim(order, 'shortage', lines, picking=self)
        return claim._open()

    def action_create_quality_claim(self):
        self.ensure_one()
        checks = self._claim_failed_checks()
        if not checks:
            raise UserError(self.env._("No failed quality check to claim on %s.", self.name))
        return checks._create_claim()

    def action_view_claims(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('standardmh_purchase_claim.action_supplier_claim')
        action['domain'] = [('picking_id', '=', self.id)]
        action['context'] = {}
        return action
