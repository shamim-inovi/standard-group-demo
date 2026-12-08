from odoo import fields, models
from odoo.exceptions import UserError


class QualityPoint(models.Model):
    _inherit = 'quality.point'

    claim_type = fields.Selection(
        [('quality', 'Quality'), ('damage', 'Damage')], string='Claim Type', default='quality',
        help="The supplier claim a failed check of this point raises (e.g. Damage for the reel condition)")


class QualityCheck(models.Model):
    _inherit = 'quality.check'

    claim_line_ids = fields.One2many('purchase.supplier.claim.line', compute='_compute_claim_line_ids')

    def _claim_lot(self):
        self.ensure_one()
        return self.lot_line_id or self.move_line_id.lot_id or (self.lot_id if 'lot_id' in self._fields else False)

    def _compute_claim_line_ids(self):
        Line = self.env['purchase.supplier.claim.line']
        for check in self:
            lot = check._claim_lot() if check.id else False
            check.claim_line_ids = Line.search([('lot_id', '=', lot.id), ('claim_state', '!=', 'cancelled')]) \
                if lot else Line

    def _claim_qty(self):
        """The failed quantity: the check's, else the quantity of its line"""
        self.ensure_one()
        return self.qty_failed or self.move_line_id.quantity or self.qty_line

    def _create_claim(self):
        """A damage / quality claim on the supplier for the failed lots (one claim per PO)"""
        checks = self.filtered(lambda c: c.quality_state == 'fail' and c.picking_id)
        if not checks:
            raise UserError(self.env._("Only a failed check of a transfer can be claimed."))
        claims = self.env['purchase.supplier.claim']
        for picking in checks.picking_id:
            order = picking._claim_purchase_order()
            if not order:
                raise UserError(self.env._("%s comes from no purchase order.", picking.name))
            picking_checks = checks.filtered(lambda c: c.picking_id == picking)
            lines = []
            for check in picking_checks:
                qty = check._claim_qty()
                expected = check.qty_line or qty
                lines.append({
                    'product': check.product_id, 'lot': check._claim_lot(),
                    'qty_expected': expected, 'qty_received': max(expected - qty, 0.0), 'qty_claimed': qty,
                    'reason': '%s: %s' % (check.title or check.point_id.title or check.name,
                                          check.failure_location_id.display_name or self.env._("failed")),
                })
            claim_type = 'damage' if any(c.point_id.claim_type == 'damage' for c in picking_checks) else 'quality'
            claims |= claims._create_claim(order, claim_type, lines, picking=picking)
        return claims[:1]._open() if len(claims) == 1 else {
            'type': 'ir.actions.act_window', 'res_model': claims._name, 'view_mode': 'list,form',
            'domain': [('id', 'in', claims.ids)]}

    def action_create_claim(self):
        return self._create_claim()
