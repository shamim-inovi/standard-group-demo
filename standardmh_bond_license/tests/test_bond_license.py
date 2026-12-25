from datetime import timedelta
from unittest.mock import patch

from psycopg2 import IntegrityError

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, TransactionCase, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestBondLicense(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.bond_limit_action = 'warn'
        cls.kg = cls.env.ref('uom.product_uom_kgm')
        cls.ton = cls.env.ref('uom.product_uom_ton')
        cls.unit = cls.env.ref('uom.product_uom_unit')
        cls.vendor = cls.env['res.partner'].create({'name': 'Huaxin Kraft'})
        Product = cls.env['product.product'].with_context(default_uom_id=cls.kg.id)
        cls.liner = Product.create({'name': 'Liner', 'is_storable': True, 'purchase_ok': True})
        cls.starch = Product.create({'name': 'Starch', 'is_storable': True, 'purchase_ok': True})
        cls.free = Product.create({'name': 'Not licensed', 'is_storable': True, 'purchase_ok': True})
        cls.today = fields.Date.context_today(cls.env['bond.license'])
        cls.license = cls.env['bond.license'].create({
            'name': 'BL-TEST-1',
            'date_start': cls.today - timedelta(days=30),
            'date_end': cls.today + timedelta(days=300),
            'line_ids': [
                Command.create({'name': 'Kraft liner', 'product_ids': [Command.set(cls.liner.ids)],
                                'uom_id': cls.kg.id, 'permitted_qty': 1000}),
                Command.create({'name': 'Starch', 'product_ids': [Command.set(cls.starch.ids)],
                                'uom_id': cls.ton.id, 'permitted_qty': 2}),
            ],
        })
        cls.license.action_activate()
        cls.liner_item, cls.starch_item = cls.license.line_ids
        # deducted at the receipt from the vendor, whatever step a module made deduct (the Storage
        # of standard_group_demo's warehouse): the deduction point tests flag their own step
        cls.env['stock.picking.type'].with_context(active_test=False).search(
            [('bond_deduct', '=', True)]).bond_deduct = False
        # every order under bond here, whatever another module narrows it to (standard_group_demo:
        # orders against an LC), except the ones marked NO-BOND
        cls.startClassPatcher(patch.object(
            type(cls.env['purchase.order']), '_bond_applies', lambda self: self.partner_ref != 'NO-BOND'))

    def _po(self, product, qty, uom=None, confirm=True):
        po = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'order_line': [Command.create({'product_id': product.id, 'product_qty': qty, 'price_unit': 10,
                                           **({'uom_id': uom.id} if uom else {})})],
        })
        if confirm:
            po.with_context(bond_limit_confirmed=True).button_confirm()
        return po

    def _receive(self, picking, qty=None):
        """Receive a picking, all or part of it (the rest in a backorder)"""
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty if qty is None else qty
            move.picked = True
        picking._action_done()
        return picking

    # ---- A. receipts --------------------------------------------------------------------

    def test_full_receipt(self):
        po = self._po(self.liner, 300)
        picking = self._receive(po.picking_ids)
        deduction = self.liner_item.deduction_ids
        self.assertEqual(len(deduction), 1)
        self.assertEqual((deduction.type, deduction.qty, deduction.picking_id, deduction.purchase_id),
                         ('receipt', 300, picking, po))
        self.assertEqual(self.liner_item.used_qty, 300)
        self.assertEqual(self.liner_item.remaining_qty, 700)
        self.assertAlmostEqual(self.liner_item.used_pct, 30.0)
        self.assertIn('700.00 kg left', picking.move_ids.bond_balance)

    def test_partial_receipts(self):
        po = self._po(self.liner, 500)
        self.assertEqual(self.liner_item.committed_qty, 500)
        first = po.picking_ids
        self._receive(first, 200)
        self.assertEqual(self.liner_item.used_qty, 200)
        self.liner_item.invalidate_recordset(['committed_qty'])
        self.assertEqual(self.liner_item.committed_qty, 300, "the rest still to receive")
        backorder = po.picking_ids - first
        self._receive(backorder)
        self.assertEqual(self.liner_item.used_qty, 500)
        self.liner_item.invalidate_recordset(['committed_qty'])
        self.assertEqual(self.liner_item.committed_qty, 0)
        self.assertEqual(len(self.liner_item.deduction_ids), 2)

    def test_vendor_return(self):
        po = self._po(self.liner, 400)
        picking = self._receive(po.picking_ids)
        returned = picking._create_return()
        returned.move_ids.product_uom_qty = 150
        self._receive(returned, 150)
        deductions = self.liner_item.deduction_ids
        self.assertEqual(sorted(deductions.mapped('type')), ['receipt', 'return'])
        self.assertEqual(deductions.filtered(lambda d: d.type == 'return').qty, -150)
        self.assertEqual(self.liner_item.used_qty, 250)

    def test_uom_conversion(self):
        """Starch licensed in tonnes, bought in kg"""
        po = self._po(self.starch, 750)
        self._receive(po.picking_ids)
        deduction = self.starch_item.deduction_ids
        self.assertAlmostEqual(deduction.qty, 0.75)
        self.assertEqual((deduction.qty_product_uom, deduction.product_uom_id), (750, self.kg))
        self.assertAlmostEqual(self.starch_item.remaining_qty, 1.25)

    def test_unconvertible_units(self):
        with self.assertRaises(ValidationError):
            self.starch_item.uom_id = self.unit
        with self.assertRaises(UserError):
            self.liner_item._to_license_uom(5, self.unit)

    def test_idempotent(self):
        po = self._po(self.liner, 100)
        picking = self._receive(po.picking_ids)
        moves = picking.move_ids
        moves._bond_deduct()
        moves._action_done()
        self.assertEqual(len(self.liner_item.deduction_ids), 1, "a move is deducted once")
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'), self.cr.savepoint():
            self.env['bond.license.deduction'].create({
                'line_id': self.liner_item.id, 'type': 'receipt', 'qty': 100, 'move_id': moves.id})

    def test_not_licensed_product(self):
        po = self._po(self.free, 50)
        self._receive(po.picking_ids)
        self.assertFalse(self.env['bond.license.deduction'].search([('product_id', '=', self.free.id)]))

    def test_no_active_license(self):
        """Licensed but no active license on the date: not deducted, a warning, an activity"""
        self.license.action_close()
        po = self._po(self.liner, 100)
        picking = self._receive(po.picking_ids)
        self.assertEqual(picking.state, 'done', "the receipt is not blocked")
        self.assertFalse(self.liner_item.deduction_ids)
        self.assertIn('No active bond license', picking.message_ids[0].body)
        self.assertTrue(picking.activity_ids)

    def test_expired_license(self):
        self.license.write({'date_start': self.today - timedelta(days=400),
                            'date_end': self.today - timedelta(days=35)})
        self.env['bond.license']._cron_check_expiry()
        self.assertEqual(self.license.state, 'expired')
        po = self._po(self.liner, 100)
        self._receive(po.picking_ids)
        self.assertFalse(self.liner_item.deduction_ids)

    def test_overlap_uses_earliest_end(self):
        later = self.license.copy({'name': 'BL-TEST-2', 'date_end': self.today + timedelta(days=500)})
        later.action_activate()
        po = self._po(self.liner, 100)
        picking = self._receive(po.picking_ids)
        self.assertEqual(self.liner_item.used_qty, 100)
        self.assertFalse(later.line_ids.filtered(lambda l: l.name == 'Kraft liner').deduction_ids)
        self.assertIn('ends first', picking.message_ids[0].body)

    def test_catch_up_receipts(self):
        """Receipts done before the license was active: deducted by Catch Up, once"""
        self.license.action_reset_draft()
        po = self._po(self.liner, 300)
        picking = self._receive(po.picking_ids)
        returned = picking._create_return()
        returned.move_ids.product_uom_qty = 50
        self._receive(returned, 50)
        free = self._po(self.free, 10)
        self._receive(free.picking_ids)
        self.assertFalse(self.liner_item.deduction_ids)
        self.license.action_activate()
        result = self.license.action_catch_up_receipts()
        self.assertEqual(result['params']['type'], 'success')
        self.assertEqual(sorted(self.liner_item.deduction_ids.mapped('qty')), [-50, 300])
        self.assertEqual(self.liner_item.used_qty, 250)
        self.assertIn('Caught up 2', self.license.message_ids[0].body)
        again = self.license.action_catch_up_receipts()
        self.assertEqual(again['params']['type'], 'info', "nothing twice")
        self.assertEqual(len(self.liner_item.deduction_ids), 2)

    # ---- B. PO confirmation ---------------------------------------------------------------

    def test_confirm_warn(self):
        self._po(self.liner, 600)  # committed, not received
        po = self._po(self.liner, 500, confirm=False)  # 600 + 500 > 1000
        action = po.button_confirm()
        self.assertEqual(po.state, 'draft')
        self.assertEqual(action['res_model'], 'bond.limit.warning.wizard')
        wizard = self.env['bond.limit.warning.wizard'].browse(action['res_id'])
        line = wizard.line_ids
        self.assertEqual((line.permitted_qty, line.used_qty, line.committed_qty, line.order_qty, line.shortfall_qty),
                         (1000, 0, 600, 500, 100))
        wizard.action_confirm()
        self.assertEqual(po.state, 'purchase')
        self.assertIn('Confirmed over the bond license balance', ' '.join(po.message_ids.mapped('body')))

    def test_confirm_within_balance(self):
        po = self._po(self.liner, 400, confirm=False)
        self.assertTrue(po.button_confirm())
        self.assertEqual(po.state, 'purchase')

    def test_confirm_block(self):
        self.company.bond_limit_action = 'block'
        received = self._po(self.liner, 700)
        self._receive(received.picking_ids)
        po = self._po(self.liner, 400, confirm=False)
        with self.assertRaisesRegex(UserError, 'short by 100.00'):
            po.button_confirm()
        self.assertEqual(po.state, 'draft')

    def test_confirm_from_another_flow(self):
        """Warn mode, confirmed by another flow (e.g. a quotation accepted): logged, no wizard"""
        po = self._po(self.liner, 1500, confirm=False)
        po.with_context(bond_limit_no_wizard=True).button_confirm()
        self.assertEqual(po.state, 'purchase')
        self.assertIn('Confirmed over the bond license balance', po.message_ids[0].body)

    def test_confirm_in_tonnes(self):
        """Starch ordered in tonnes against a 2 t license"""
        po = self._po(self.starch, 3, uom=self.ton, confirm=False)
        action = po.button_confirm()
        wizard = self.env['bond.limit.warning.wizard'].browse(action['res_id'])
        self.assertAlmostEqual(wizard.line_ids.shortfall_qty, 1.0)

    # ---- C/D. balance, expiry, opening --------------------------------------------------

    def test_low_balance_activity(self):
        self.assertFalse(self.license.activity_ids)
        po = self._po(self.liner, 950)
        self._receive(po.picking_ids)
        self.assertTrue(self.liner_item.low_balance_notified)
        self.assertEqual(len(self.license.activity_ids), 1)
        po2 = self._po(self.liner, 10)
        self._receive(po2.picking_ids)
        self.assertEqual(len(self.license.activity_ids), 1, "once")

    def test_expiry_activity(self):
        self.license.date_end = self.today + timedelta(days=20)
        self.env['bond.license']._cron_check_expiry()
        self.assertEqual(self.license.state, 'active')
        self.assertTrue(self.license.expiry_notified)
        self.assertEqual(len(self.license.activity_ids), 1)
        self.env['bond.license']._cron_check_expiry()
        self.assertEqual(len(self.license.activity_ids), 1, "once")

    def test_opening_and_adjustment(self):
        wizard = Form(self.env['bond.adjustment.wizard'].with_context(default_license_id=self.license.id))
        wizard.line_id = self.liner_item
        wizard.type = 'opening'
        wizard.qty = 250
        wizard.save().action_apply()
        self.assertEqual(self.liner_item.used_qty, 250)
        with self.assertRaises(IntegrityError), mute_logger('odoo.sql_db'), self.cr.savepoint():
            self.env['bond.license.deduction'].create({'line_id': self.liner_item.id, 'type': 'opening', 'qty': 1})
        with self.assertRaises(ValidationError):
            self.env['bond.license.deduction'].create({'line_id': self.liner_item.id, 'type': 'adjustment', 'qty': -5})
        self.env['bond.license.deduction'].create(
            {'line_id': self.liner_item.id, 'type': 'adjustment', 'qty': -50, 'reason': 'Customs audit'})
        self.assertEqual(self.liner_item.used_qty, 200)

    def test_access(self):
        """A Bond User reads, cannot adjust; a Bond Manager adjusts"""
        user = self.env['res.users'].create({
            'name': 'Bond user', 'login': 'bond_user',
            'group_ids': [Command.set([self.env.ref('standardmh_bond_license.group_bond_user').id])],
        })
        manager = self.env['res.users'].create({
            'name': 'Bond manager', 'login': 'bond_manager',
            'group_ids': [Command.set([self.env.ref('standardmh_bond_license.group_bond_manager').id])],
        })
        self.assertEqual(self.license.with_user(user).name, 'BL-TEST-1')
        with self.assertRaises(Exception):
            self.env['bond.license.deduction'].with_user(user).create(
                {'line_id': self.liner_item.id, 'type': 'adjustment', 'qty': 5, 'reason': 'x'})
        self.env['bond.license.deduction'].with_user(manager).create(
            {'line_id': self.liner_item.id, 'type': 'adjustment', 'qty': 5, 'reason': 'x'})
        po = self._po(self.liner, 100)
        self._receive(po.picking_ids)
        receipt = self.liner_item.deduction_ids.filtered(lambda d: d.type == 'receipt')
        with self.assertRaises(Exception):
            receipt.with_user(manager).qty = 1

    def test_statement_report(self):
        po = self._po(self.liner, 120)
        self._receive(po.picking_ids)
        html = self.env['ir.actions.report']._render_qweb_html(
            'standardmh_bond_license.action_report_bond_statement', self.license.ids,
            data={'date_from': str(self.today - timedelta(days=30)), 'date_to': str(self.today)})[0]
        self.assertIn(b'Bond License Balance Statement', html)
        self.assertIn(b'880.00', html)

    def test_order_not_under_bond(self):
        """An order outside the bond (not against an LC): not checked, committed nor deducted"""
        self._po(self.liner, 900)
        po = self._po(self.liner, 500, confirm=False)
        po.partner_ref = 'NO-BOND'
        self.assertFalse(po.order_line.bond_balance)
        self.assertTrue(po.button_confirm())  # 900 + 500 > 1000: no wizard
        self.assertEqual(po.state, 'purchase')
        self.liner_item.invalidate_recordset(['committed_qty'])
        self.assertEqual(self.liner_item.committed_qty, 900)
        self._receive(po.picking_ids)
        self.assertFalse(self.env['bond.license.deduction'].search([('purchase_id', '=', po.id)]))
        self.assertEqual(self.liner_item.used_qty, 0)

    # ---- B. deduction point: a step of a multi-step route (NEW-09) -------------------------

    def _three_step(self, flag_storage=True):
        """A warehouse receiving in 3 steps (Input > Quality Control > Stock), its Storage step
        deducting the bond license"""
        warehouse = self.env['stock.warehouse'].create({
            'name': 'Bonded WH', 'code': 'BWH', 'reception_steps': 'three_steps', 'company_id': self.company.id})
        warehouse.store_type_id.bond_deduct = flag_storage
        return warehouse

    def _po_to(self, warehouse, product, qty, uom=None):
        po = self._po(product, qty, uom=uom, confirm=False)
        po.picking_type_id = warehouse.in_type_id
        po.with_context(bond_limit_confirmed=True).button_confirm()
        return po

    def _next_step(self, picking):
        """The transfer the next step of the goods is in (made when the previous one is done)"""
        return picking.move_ids.move_dest_ids.picking_id.filtered(lambda p: p.state not in ('done', 'cancel'))

    def _to_storage(self, warehouse, po):
        """Receipt and quality control done: the storage transfer"""
        receipt = self._receive(po.picking_ids)
        qc = self._next_step(receipt)
        self.assertEqual(qc.picking_type_id, warehouse.qc_type_id)
        self._receive(qc)
        storage = self._next_step(qc)
        self.assertEqual(storage.picking_type_id, warehouse.store_type_id)
        return storage

    def test_deducted_at_storage(self):
        """Nothing at the receipt nor at quality control; at Storage the quantity, in the item's
        unit, with the storage transfer as the source"""
        warehouse = self._three_step()
        po = self._po_to(warehouse, self.starch, 750)
        storage = self._to_storage(warehouse, po)
        self.assertFalse(self.starch_item.deduction_ids, "not before the storage")
        self.assertAlmostEqual(self.starch_item.remaining_qty, 2)
        self._receive(storage)
        deduction = self.starch_item.deduction_ids
        self.assertEqual(len(deduction), 1)
        self.assertEqual((deduction.type, deduction.picking_id, deduction.purchase_id), ('receipt', storage, po))
        self.assertAlmostEqual(deduction.qty, 0.75, msg="750 kg as tonnes")
        self.assertAlmostEqual(self.starch_item.remaining_qty, 1.25)

    def test_partial_storage(self):
        warehouse = self._three_step()
        po = self._po_to(warehouse, self.liner, 500)
        storage = self._to_storage(warehouse, po)
        self._receive(storage, 200)
        self.assertEqual(self.liner_item.used_qty, 200, "only what was stored")
        backorder = self.env['stock.picking'].search([('backorder_id', '=', storage.id)])
        self.assertTrue(backorder)
        self._receive(backorder)
        self.assertEqual(self.liner_item.used_qty, 500)
        self.assertEqual(len(self.liner_item.deduction_ids), 2)

    def test_return_after_storage(self):
        """Sent back to the vendor from stock: the balance comes back to the same item"""
        warehouse = self._three_step()
        po = self._po_to(warehouse, self.liner, 400)
        storage = self._receive(self._to_storage(warehouse, po))
        returned = storage._create_return()
        vendor_location = self.env.ref('stock.stock_location_suppliers')
        returned.location_dest_id = vendor_location
        returned.move_ids.write({'location_dest_id': vendor_location.id, 'product_uom_qty': 150})
        self._receive(returned, 150)
        back = self.liner_item.deduction_ids.filtered(lambda d: d.type == 'return')
        self.assertEqual((back.qty, back.purchase_id), (-150, po))
        self.assertEqual(self.liner_item.used_qty, 250)

    def test_no_flag_deducts_at_receipt(self):
        """Without a flagged step, a multi-step receipt still deducts at the receipt from the vendor"""
        warehouse = self._three_step(flag_storage=False)
        po = self._po_to(warehouse, self.liner, 300)
        receipt = self._receive(po.picking_ids)
        self.assertEqual(self.liner_item.deduction_ids.picking_id, receipt)
        self._receive(self._next_step(receipt))
        self.assertEqual(self.liner_item.used_qty, 300, "once")

    def test_flag_after_an_earlier_deduction(self):
        """Goods deducted at the receipt before the storage step was flagged: not again at Storage"""
        warehouse = self._three_step(flag_storage=False)
        po = self._po_to(warehouse, self.liner, 300)
        receipt = self._receive(po.picking_ids)
        qc = self._next_step(receipt)
        warehouse.store_type_id.bond_deduct = True
        self._receive(qc)
        self._receive(self._next_step(qc))
        self.assertEqual(self.liner_item.deduction_ids.picking_id, receipt)
        self.assertEqual(self.liner_item.used_qty, 300)
