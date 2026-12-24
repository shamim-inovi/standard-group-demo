from odoo.fields import Command
from odoo.tests import TransactionCase, tagged

from .common import customs_documents, lc_accepted


@tagged('post_install', '-at_install')
class TestImportBond(TransactionCase):
    """NEW-09: on the import route, the bond license is deducted at the Storage step (into
    WH/Stock), at no earlier step"""

    def _done(self, picking):
        customs_documents(picking)
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        picking._action_done()

    def test_deducted_at_storage(self):
        warehouse = self.env.ref('stock.warehouse0')
        self.assertTrue(warehouse.store_type_id.bond_deduct)
        self.assertFalse(self.env.ref('standard_group_demo.pkg_picking_type_import_release').bond_deduct)
        item = self.env.ref('standard_group_demo.pkg_bond_line_liner')
        self.assertEqual(item.license_id.state, 'active')
        # a liner of the license, not tracked by lot and without quality points: only the route
        kg = self.env.ref('uom.product_uom_kgm')
        liner = self.env['product.product'].with_context(default_uom_id=kg.id).create(
            {'name': 'Liner (test)', 'is_storable': True, 'purchase_ok': True})
        item.product_ids = [Command.link(liner.id)]
        vendor = self.env.ref('standard_group_demo.pkg_vendor_cn_huaxin')
        order = self.env['purchase.order'].create({
            'sg_cf_agent_id': self.env.ref('standard_group_demo.pkg_vendor_halishahar_cnf').id,
            'partner_id': vendor.id, 'lc_type': 'sight',
            'order_line': [Command.create({'product_id': liner.id, 'product_qty': 20000, 'price_unit': 0.7})],
        })
        order._sg_set_receipt_type()
        self.assertEqual(order.picking_type_id, self.env.ref('standard_group_demo.pkg_picking_type_import_ship'))
        order.with_context(bond_limit_no_wizard=True).button_confirm()
        lc_accepted(order)
        remaining = item.remaining_qty

        picking = order.picking_ids
        steps = []
        while picking:
            self._done(picking)
            steps.append(picking)
            if picking.picking_type_id != warehouse.store_type_id:
                item.invalidate_recordset(['remaining_qty', 'used_qty'])
                self.assertEqual(item.remaining_qty, remaining, "nothing deducted at %s" % picking.picking_type_id.name)
            picking = picking.move_ids.move_dest_ids.picking_id.filtered(lambda p: p.state not in ('done', 'cancel'))
        self.assertEqual(len(steps), 7, "Shipment on Board ... Gate Entry, Quality Control, Storage")
        self.assertEqual(steps[-1].picking_type_id, warehouse.store_type_id)
        self.assertEqual(steps[-1].location_dest_id, warehouse.lot_stock_id)

        item.invalidate_recordset(['remaining_qty', 'used_qty'])
        self.assertEqual(item.remaining_qty, remaining - 20000)
        deduction = self.env['bond.license.deduction'].search([('purchase_id', '=', order.id)])
        self.assertEqual((len(deduction), deduction.picking_id, deduction.qty), (1, steps[-1], 20000))
