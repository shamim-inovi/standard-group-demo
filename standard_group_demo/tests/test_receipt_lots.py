from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import Form, TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestReceiptLots(TransactionCase):
    """Validate on a receipt without lot numbers: a dialog that makes them, no error"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        cls.reel = ref('standard_group_demo.pkg_reel_liner_150_42')
        cls.starch = cls.env['product.product'].create({
            'name': 'Adhesive (lot test)', 'is_storable': True, 'tracking': 'lot', 'lot_code': 'ADH'})
        cls.machine = cls.env['product.product'].create({
            'name': 'Knife (serial test)', 'is_storable': True, 'tracking': 'serial'})
        cls.user = cls.env['res.users'].create({
            'name': 'Store Keeper', 'login': 'store_keeper_lots',
            'group_ids': [Command.set(ref('stock.group_stock_user').ids)]})

    def _receipt(self, *products, picking_type=None):
        picking_type = picking_type or self.env.ref('stock.warehouse0').in_type_id
        picking = self.env['stock.picking'].create({
            'picking_type_id': picking_type.id,
            'location_id': self.env.ref('stock.stock_location_suppliers').id,
            'location_dest_id': picking_type.default_location_dest_id.id,
            'move_ids': [Command.create({
                'product_id': product.id, 'product_uom_qty': qty, 'uom_id': product.uom_id.id,
                'location_id': self.env.ref('stock.stock_location_suppliers').id,
                'location_dest_id': picking_type.default_location_dest_id.id,
            }) for product, qty in products]})
        picking.action_confirm()
        return picking.with_user(self.user)

    def _wizard(self, action):
        self.assertEqual(action['res_model'], 'sg.receipt.lot.wizard')
        return self.env[action['res_model']].with_user(self.user).browse(action['res_id'])

    def test_validate_makes_the_lots(self):
        picking = self._receipt((self.reel, 10000), (self.starch, 7))
        self.assertTrue(picking.sg_lots_missing)
        wizard = self._wizard(picking.button_validate())
        self.assertNotEqual(picking.state, 'done')
        self.assertEqual(wizard.line_ids.mapped('lot_count'), [1, 1])
        self.assertFalse(wizard.reel_ids, "the weights are asked at a Gate Entry only")
        first_lot = wizard.line_ids[0].first_lot
        self.assertTrue(first_lot.startswith('KPR-L-150-42-'))
        with Form(wizard) as form, form.line_ids.edit(0) as line:
            line.lot_count = 3
        wizard.action_assign_and_validate()
        self.assertEqual(picking.state, 'done')
        reels = picking.move_line_ids.filtered(lambda l: l.product_id == self.reel)
        self.assertEqual(len(reels.lot_id), 3, "one lot per reel")
        self.assertAlmostEqual(sum(reels.mapped('quantity')), 10000)
        self.assertEqual(reels.lot_id.sorted('name')[0].name, first_lot, "the number announced")
        starch = picking.move_line_ids - reels
        self.assertEqual((len(starch.lot_id), starch.quantity), (1, 7))

    def test_lots_only_then_validate(self):
        picking = self._receipt((self.reel, 500))
        self._wizard(picking.action_sg_assign_lots()).action_assign()
        self.assertNotEqual(picking.state, 'done')
        self.assertFalse(picking.sg_lots_missing)
        with self.assertRaises(UserError):
            picking.action_sg_assign_lots()
        picking.button_validate()
        self.assertEqual(picking.state, 'done')

    def test_serial_and_number_already_used(self):
        sequence = self.starch.lot_sequence_id
        used = sequence.get_next_char(sequence.number_next_actual)
        self.env['stock.lot'].create({'name': used, 'product_id': self.starch.id})
        picking = self._receipt((self.machine, 3), (self.starch, 5))
        self._wizard(picking.button_validate()).action_assign_and_validate()
        self.assertEqual(picking.state, 'done')
        machines = picking.move_line_ids.filtered(lambda l: l.product_id == self.machine)
        self.assertEqual(len(machines.lot_id), 3)
        starch = picking.move_line_ids - machines
        self.assertNotEqual(starch.lot_id.name, used, "a number already used is not given again")

    def test_import_shipment_and_lots_given(self):
        picking = self._receipt((self.reel, 1000), picking_type=self.env.ref(
            'standard_group_demo.pkg_picking_type_import_ship'))
        picking.button_validate()
        self.assertEqual(picking.state, 'done', "no dialog: the lots are made at the Gate Entry")
        self.assertFalse(picking.move_line_ids.lot_id)
        # a number entered by hand: validated as before
        picking = self._receipt((self.reel, 1000))
        picking.move_line_ids.lot_name = 'MILL-REEL-7'
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        self.assertEqual(picking.move_line_ids.lot_id.name, 'MILL-REEL-7')

    def test_untracked_products_no_dialog(self):
        """Not tracked, also a product without stock (its tracking is empty): validated at once"""
        untracked = self.env['product.product'].create({'name': 'Rope', 'is_storable': True})
        not_stored = self.env['product.product'].create({'name': 'Tape', 'type': 'consu'})
        picking = self._receipt((untracked, 5), (not_stored, 5))
        self.assertFalse(picking.sg_lots_missing)
        picking.button_validate()
        self.assertEqual(picking.state, 'done')

    def test_draft_receipt(self):
        """Validate on a draft: confirmed, then the dialog"""
        picking = self._receipt((self.reel, 800)).sudo().copy().with_user(self.user)
        self.assertEqual(picking.state, 'draft')
        self._wizard(picking.button_validate()).action_assign_and_validate()
        self.assertEqual((picking.state, picking.move_ids.quantity), ('done', 800))
