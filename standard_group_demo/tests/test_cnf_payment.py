from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import Form, new_test_user, tagged

from .test_import_trucks import ImportTrucksCommon
from .test_shortage_account import ShortageCommon


@tagged('post_install', '-at_install')
class TestCnfPayment(ImportTrucksCommon):
    """The C&F agent: agent and amount in a dialog on the transfer into stock, billed, a landed cost,
    paid"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.karnaphuli = cls.env.ref('standard_group_demo.pkg_vendor_karnaphuli_clearing')
        cls.service = cls.env.ref('standard_group_demo.pkg_product_cnf_clearing').product_variant_id
        cls.liner.categ_id = cls.env['product.category'].create({
            'name': 'Average (C&F test)', 'property_cost_method': 'average'})
        cls.accountant = new_test_user(
            cls.env, 'cnf_billing', groups='account.group_account_invoice,stock.group_stock_user')

    def _stored(self):
        picking = self.order.picking_ids
        while True:
            self._done(picking)
            following = self._next(picking)
            if not following:
                return picking
            self.assertFalse(picking.sg_cnf_state, "only once in stock")
            with self.assertRaises(UserError):
                picking.action_sg_pay_cnf()
            picking = following

    def _store(self, picking):
        while following := self._next(self._done(picking)):
            picking = following
        return picking

    def _wizard(self, picking, **values):
        action = picking.action_sg_pay_cnf()
        self.assertEqual(action['res_model'], 'sg.cnf.bill.wizard')
        wizard = self.env[action['res_model']].with_env(picking.env).browse(action['res_id'])
        wizard.write(values)
        return wizard

    def _refresh(self):
        self.env.flush_all()
        self.env.invalidate_all()

    def test_bill_landed_cost_and_payment(self):
        picking = self._stored()
        self.assertEqual(picking.location_dest_id, picking.picking_type_id.warehouse_id.lot_stock_id)
        self.assertEqual((picking.sg_cnf_state, picking.sg_cnf_bill_count), ('to_bill', 0))
        shipment = self.order.picking_ids.move_ids.filtered('is_in')
        value, cost = shipment.value, self.liner.standard_price
        picking = picking.with_user(self.accountant)
        wizard = self._wizard(picking)
        self.assertEqual(wizard.partner_id, self.cf_agent, "the PO's agent to start with")
        with Form(wizard) as form:
            form.amount = 40000
        action = wizard.action_bill_and_pay()
        self._refresh()
        bill = shipment.picking_id._sg_cnf_bills()
        self.assertRecordValues(bill, [{
            'state': 'posted', 'partner_id': self.cf_agent.id, 'amount_total': 40000, 'amount_tax': 0,
            'invoice_origin': self.order.name}])
        self.assertEqual(bill.invoice_line_ids.product_id, self.service)
        self.assertNotIn(bill, self.order.invoice_ids, "not a bill of the goods (the LC pays those)")
        landed = bill.landed_costs_ids
        self.assertEqual((landed.state, landed.amount_total, landed.picking_ids), ('done', 40000, shipment.picking_id))
        self.assertAlmostEqual(shipment.value, value + 40000)
        self.assertAlmostEqual(self.liner.standard_price, cost + 2, msg="40,000 on 20,000 kg")
        self.assertIn(bill.name, ' '.join(self.order.message_ids.mapped('body')))
        # the payment dialog closed: the button opens it again, never a second bill
        self.assertEqual((picking.sg_cnf_state, picking.sg_cnf_bill_count), ('to_pay', 1))
        self.assertEqual(picking.action_sg_pay_cnf()['res_model'], 'account.payment.register')
        with self.assertRaisesRegex(UserError, 'billed already'):
            wizard.action_bill()
        Form.from_action(self.env, action).save().action_create_payments()
        self._refresh()
        self.assertEqual(picking.sg_cnf_state, 'paid')
        with self.assertRaises(UserError):
            picking.action_sg_pay_cnf()
        self.assertEqual(picking.action_sg_view_cnf_bills()['res_id'], bill.id)

    def test_other_agent_bill_only(self):
        """Another agent than the PO's; the bill now, paid later; reset to draft: opened, not paid"""
        picking = self._stored().with_user(self.accountant)
        self.assertIn(self.karnaphuli, self.env['res.partner'].search(self.order._sg_cf_agent_domain()))
        action = self._wizard(picking, partner_id=self.karnaphuli.id, amount=15000).action_bill()
        bill = self.env['account.move'].browse(action['res_id'])
        self.assertEqual((bill.partner_id, bill.amount_total, bill.payment_state), (self.karnaphuli, 15000, 'not_paid'))
        self.assertEqual(self.order.sg_cf_agent_id, self.cf_agent, "the PO keeps its own")
        self._refresh()
        self.assertEqual(picking.sg_cnf_state, 'to_pay')
        bill.button_draft()
        self._refresh()
        self.assertEqual(picking.action_sg_pay_cnf()['res_id'], bill.id)

    def test_agent_and_amount_required(self):
        picking = self._stored()
        for values in ({'amount': 0}, {'amount': -5}, {'amount': 100, 'partner_id': False}):
            with self.assertRaisesRegex(UserError, 'agent and the amount'):
                self._wizard(picking, **values).action_bill()
        self.assertEqual(picking.sg_cnf_state, 'to_bill')

    def test_billed_by_hand(self):
        """A C&F Clearing bill already made a landed cost of the shipment: not billed again"""
        picking = self._stored()
        shipment = self.order.picking_ids.filtered(lambda p: p.picking_type_id == self.ship)
        bill = self.env['account.move'].create({
            'move_type': 'in_invoice', 'partner_id': self.cf_agent.id, 'invoice_date': '2026-12-01',
            'invoice_line_ids': [Command.create({
                'product_id': self.service.id, 'price_unit': 9000, 'tax_ids': False, 'is_landed_costs_line': True})]})
        bill.action_post()
        cost = self.env['stock.landed.cost'].browse(bill.button_create_landed_costs()['res_id'])
        cost.picking_ids = shipment
        cost.button_validate()
        self._refresh()
        self.assertEqual((picking.sg_cnf_state, picking.sg_cnf_bill_count), ('to_pay', 1))
        self.assertEqual(picking.action_sg_pay_cnf()['res_model'], 'account.payment.register')

    def test_two_deliveries_of_one_shipment(self):
        """The gate receives the shipment in two parts: its agent is billed once, on the whole"""
        gate = self._next(self._done(self._to_release()))
        gate.sg_gate_truck_ids.action_check()
        gate.move_ids.write({'quantity': 12000, 'picked': True})
        gate._action_done()
        backorder = self.env['stock.picking'].search([('backorder_id', '=', gate.id)])
        self.assertEqual((gate.state, backorder.move_ids.product_uom_qty), ('done', 8000))
        first = self._store(self._next(gate))
        shipment = self.order.picking_ids.move_ids.filtered('is_in')
        value = shipment.value
        self.assertEqual(first.sg_cnf_state, 'to_bill')
        self._wizard(first, amount=20000).action_bill()
        second = self._store(backorder)
        self._refresh()
        self.assertNotEqual(first, second)
        self.assertEqual((first.sg_cnf_state, second.sg_cnf_state), ('to_pay', 'to_pay'))
        self.assertAlmostEqual(shipment.value, value + 20000)

    def test_local_receipt_and_rights(self):
        """No C&F agent on a local purchase; no billing rights, no dialog"""
        picking = self._stored()
        clerk = new_test_user(self.env, 'cnf_clerk', groups='stock.group_stock_user')
        self.assertEqual(picking.with_user(clerk).sg_cnf_state, 'to_bill')
        with self.assertRaises(AccessError):
            picking.with_user(clerk).action_sg_pay_cnf()
        self.assertNotIn('action_sg_pay_cnf', picking.with_user(clerk).get_view(view_type='form')['arch'])
        self.assertIn('action_sg_pay_cnf', picking.with_user(self.accountant).get_view(view_type='form')['arch'])
        order = self.env['purchase.order'].create({
            'partner_id': self.env.ref('standard_group_demo.pkg_vendor_meghna_transport').id,
            'order_line': [Command.create({'product_id': self.liner.id, 'product_qty': 100, 'price_unit': 50})]})
        order.button_confirm()
        picking = self._store(order.picking_ids)
        self.assertTrue(picking._sg_in_stock())
        self.assertFalse(picking.sg_cnf_state)
        with self.assertRaises(UserError):
            picking.action_sg_pay_cnf()


@tagged('post_install', '-at_install')
class TestCnfShortage(ShortageCommon):
    """100 of 10,000 kg missing at the gate: the C&F amount is spread as the trucks' charge is"""

    def _store(self, gate):
        picking = self._next(gate)
        while following := self._next(self._finish(picking)):
            picking = following
        return picking

    def _finish(self, picking):
        picking.move_ids.picked = True
        picking._action_done()
        return picking

    def test_cnf_as_transport(self):
        gate = self._short()
        claim = self._claim(gate)
        self._settle(claim, 60)
        picking = self._store(gate)
        self.assertEqual((picking.sg_cnf_state, picking.sg_transport_state), ('to_bill', 'to_bill'))
        self.assertAlmostEqual(self.reel.total_value, 1449360)
        self.assertEqual(self._balance(self.shortage), 7320)

        # the C&F agent: 20,000 on the 10,000 kg shipped, 2 per kg
        wizard = self.env['sg.cnf.bill.wizard'].browse(picking.action_sg_pay_cnf()['res_id'])
        wizard.amount = 20000
        action = wizard.action_bill_and_pay()
        bill = picking._sg_shipments()._sg_cnf_bills()
        self.assertEntry(bill, [(self.clearing, 20000, 0), (self.payable, 0, 20000)])
        self.assertEntry(bill.landed_costs_ids.account_move_id, [(self.stock_account, 20000, 0), (self.clearing, 0, 20000)])
        self.env.invalidate_all()
        self.assertAlmostEqual(self.reel.total_value, 1449360 + 19800)
        self.assertEqual(self._balance(self.shortage), 7320 + 200)
        self.assertAlmostEqual(self.reel.standard_price, 148.4)
        Form.from_action(self.env, action).save().action_create_payments()
        self.env.invalidate_all()
        self.assertEqual((picking.sg_cnf_state, picking.sg_transport_state), ('paid', 'to_bill'), "the trucks apart")

        # the truck, the same amount: the same shares
        wizard = self.env['sg.transport.bill.wizard'].browse(picking.action_sg_pay_transport()['res_id'])
        wizard.line_ids.write({
            'partner_id': self.env.ref('standard_group_demo.pkg_vendor_meghna_transport').id, 'charge': 20000})
        wizard.action_bill()
        self.env.invalidate_all()
        self.assertAlmostEqual(self.reel.total_value, 1449360 + 2 * 19800)
        self.assertEqual(self._balance(self.shortage), 7320 + 2 * 200)
        self.assertEqual((picking.sg_cnf_bill_count, picking.sg_transport_bill_count), (1, 1))
        self.assertAlmostEqual(claim.sg_loss_value, 14640 + 400)
