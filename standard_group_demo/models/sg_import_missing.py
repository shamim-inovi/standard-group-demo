from collections import defaultdict

from odoo import models


class StockPicking(models.Model):
    """An import step closed with less than expected and no backorder: the goods that did not come
    leave the location before it (at sea, at the port, on the road). Left there, they stay in the
    stock value for ever, and a later import of the product may take them."""
    _inherit = 'stock.picking'

    def _sg_missing_goods_types(self):
        """The import steps after the shipment: what they do not receive is still on its way"""
        types = self.env['stock.picking.type']
        for step in ('discharge', 'customs', 'release', 'gate'):
            types |= self.env.ref('standard_group_demo.pkg_picking_type_import_%s' % step, raise_if_not_found=False) or types
        return types

    def _action_done(self):
        types = self._sg_missing_goods_types()
        todo = self.filtered(lambda p: p.picking_type_id in types).move_ids.filtered(
            lambda m: m.state not in ('done', 'cancel'))
        res = super()._action_done()
        # with a backorder, the demand is what came; without, Odoo keeps it (and cancels a move that
        # received nothing)
        todo.exists().filtered(lambda m: m.state in ('done', 'cancel') and m.picking_id.state == 'done')._sg_remove_missing_goods()
        return res


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _sg_missing_quantities(self):
        """What the move did not take of the goods brought by the moves before it, per lot: never more
        than they brought, nor than what is free there"""
        self.ensure_one()
        unit = self.product_id.uom_id

        def quantity(line):
            return line.uom_id._compute_quantity(line.quantity, unit)

        received = self.quantity if self.state == 'done' else 0.0
        missing = self.uom_id._compute_quantity(self.product_uom_qty - received, unit)
        left = defaultdict(float)
        origins = self.move_orig_ids.filtered(lambda m: m.state == 'done')
        for line in origins.move_line_ids.filtered(lambda l: l.location_dest_id == self.location_id):
            left[line.lot_id] += quantity(line)
        no_lot = self.env['stock.lot']
        for line in origins.move_dest_ids.filtered(lambda m: m.state not in ('draft', 'cancel')).move_line_ids:
            # a lot made at the gate: taken from the goods that came without one
            left[line.lot_id if line.lot_id in left else no_lot] -= quantity(line)
        result = {}
        for lot, qty in left.items():
            available = self.env['stock.quant']._get_available_quantity(
                self.product_id, self.location_id, lot_id=lot or None, strict=True)
            qty = unit.round(min(missing, qty, available))
            if unit.compare(qty, 0) > 0:
                result[lot] = qty
                missing -= qty
        return result

    def _sg_remove_missing_goods(self):
        """Odoo's scrap, linked to the transfer (its Scraps button), to Import / Missing Goods: the
        loss is valued as any scrap, on that location's Loss Account when it has one"""
        location = self.env.ref('standard_group_demo.pkg_location_import_missing', raise_if_not_found=False)
        if not location:
            return
        for move in self.filtered(lambda m: m.location_id.usage in ('internal', 'transit')):
            product, picking = move.product_id, move.picking_id
            for lot, qty in move._sg_missing_quantities().items():
                line = {'product_id': product.id, 'uom_id': product.uom_id.id, 'quantity': qty, 'lot_id': lot.id,
                        'location_id': move.location_id.id, 'location_dest_id': location.id, 'company_id': move.company_id.id}
                scrap = self.env['stock.move'].create({
                    'product_id': product.id, 'uom_id': product.uom_id.id, 'product_uom_qty': qty, 'is_scrap': True,
                    'location_id': move.location_id.id, 'location_dest_id': location.id, 'picking_id': picking.id,
                    'origin': picking.name, 'company_id': move.company_id.id, 'move_line_ids': [(0, 0, line)]})
                scrap._action_scrap()
                picking.message_post(body=self.env._(
                    "%(qty)s %(unit)s %(product)s did not arrive (no backorder): moved from %(origin)s to %(location)s, %(reference)s.",
                    qty=('%.4f' % qty).rstrip('0').rstrip('.'), unit=product.uom_id.name, product=product.display_name,
                    origin=move.location_id.display_name, location=location.display_name, reference=scrap.reference))
