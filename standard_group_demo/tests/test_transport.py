from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import Form, new_test_user, tagged

from .test_import_trucks import ImportTrucksCommon


@tagged('post_install', '-at_install')
class TestTransport(ImportTrucksCommon):
    """The trucks' transport: agency and charge on the truck, billed, a landed cost, paid from the
    transfer into stock"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.meghna = cls.env.ref('standard_group_demo.pkg_vendor_meghna_transport')
        cls.dhaleshwari = cls.env.ref('standard_group_demo.pkg_vendor_dhaleshwari_trucks')
        cls.liner.categ_id = cls.env['product.category'].create({
            'name': 'Average (transport test)', 'property_cost_method': 'average'})
        cls.accountant = new_test_user(
            cls.env, 'transport_billing', groups='account.group_account_invoice,stock.group_stock_user')

    def _stored(self, trucks_values, check=None):
        release = self._to_release()
        trucks = self.env['sg.import.truck']
        for number, values in enumerate(trucks_values):
            truck = self._truck(release, 'TR-%s' % number, 20000 / len(trucks_values), 20)
            truck.write(values)
            trucks |= truck
        self._done(release)
        gate = self._next(release)
        if check:
            check(trucks)
        picking = self._next(self._done(gate))
        while True:
            self._done(picking)
            following = self._next(picking)
            if not following:
                return picking, trucks
            self.assertFalse(picking.sg_transport_state, "only once in stock")
            picking = following

    def _pay(self, action):
        register = Form.from_action(self.env, action).save()
        register.action_create_payments()
        self.env.flush_all()
        self.env.invalidate_all()

    def test_agency_price(self):
        truck = self._truck(self._to_release(), 'T1', 20000, 40)
        truck.transport_partner_id = self.meghna
        price = self.env.ref('standard_group_demo.pkg_supplierinfo_meghna_inbound_transport')
        expected = price.currency_id._convert(price.price, truck.currency_id, truck.company_id)
        self.assertAlmostEqual(truck.transport_charge, expected, 2, "the agency's price of Inbound Transport")
        truck.transport_charge = 25000
        truck.transport_partner_id = self.dhaleshwari
        self.assertEqual(truck.transport_charge, 25000, "no price: the charge is kept")
        self.assertIn(self.dhaleshwari, self.env['res.partner'].search(truck._transport_partner_domain()))

    def test_bill_landed_cost_and_payment(self):
        picking, trucks = self._stored([
            {'transport_partner_id': self.meghna.id, 'transport_charge': 22000},
            {'transport_partner_id': self.meghna.id, 'transport_charge': 18000},
        ])
        self.assertEqual(picking.location_dest_id, picking.picking_type_id.warehouse_id.lot_stock_id)
        self.assertEqual(picking.sg_transport_state, 'to_bill')
        shipment = self.order.picking_ids.move_ids.filtered('is_in')
        value = shipment.value
        cost = self.liner.standard_price
        picking = picking.with_user(self.accountant)
        action = picking.action_sg_pay_transport()
        wizard = self.env[action['res_model']].with_user(self.accountant).browse(action['res_id'])
        self.assertEqual(wizard.line_ids.mapped('charge'), [22000, 18000])
        action = wizard.action_bill_and_pay()
        bill = trucks.transport_bill_id
        self.assertEqual((len(bill), bill.state, bill.partner_id, bill.amount_total), (1, 'posted', self.meghna, 40000))
        self.assertEqual(bill.invoice_origin, self.order.name)
        self.assertNotIn(bill, self.order.invoice_ids, "not a bill of the goods (the LC pays those)")
        landed = bill.sudo().landed_costs_ids
        self.assertEqual((landed.state, landed.amount_total, landed.picking_ids), ('done', 40000, shipment.picking_id))
        self.assertAlmostEqual(shipment.value, value + 40000)
        self.assertAlmostEqual(self.liner.standard_price, cost + 2, msg="40,000 on 20,000 kg")
        self.env.invalidate_all()
        self.assertEqual(picking.sg_transport_state, 'to_pay', "the payment dialog closed: still to pay")
        self.assertEqual(picking.action_sg_pay_transport()['res_model'], 'account.payment.register')
        self._pay(action)
        self.assertEqual(set(trucks.mapped('transport_state')), {'paid'})
        self.assertEqual(picking.sg_transport_state, 'paid')
        self.assertEqual(picking.sg_transport_bill_count, 1)
        with self.assertRaises(UserError):
            picking.action_sg_pay_transport()
        with self.assertRaises(UserError):
            trucks[0].transport_charge = 1
        with self.assertRaises(UserError):
            trucks[0].unlink()

    def test_truck_of_the_popup(self):
        """The agency and the charge entered in the Customs Release & Dispatch popup: Pay Transport"""
        release = self._to_release()
        wizard = self.env['sg.release.truck.wizard'].browse(release.button_validate()['res_id'])
        with Form(wizard) as form:
            form.truck_number = 'TR-POPUP'
            form.transport_partner_id = self.meghna
            form.transport_charge = 21000
        wizard.action_validate()
        truck = release.sg_truck_ids
        picking = release
        while following := self._next(picking):
            picking = self._done(following)
        self.assertEqual(picking.sg_transport_state, 'to_bill')
        action = picking.with_user(self.accountant).action_sg_pay_transport()
        wizard = self.env[action['res_model']].with_user(self.accountant).browse(action['res_id'])
        self.assertRecordValues(wizard.line_ids, [{
            'truck_id': truck.id, 'partner_id': self.meghna.id, 'charge': 21000, 'qty_total': 20000}])
        self._pay(wizard.action_bill_and_pay())
        self.assertEqual((truck.transport_bill_id.amount_total, truck.transport_state, picking.sg_transport_state),
                         (21000, 'paid', 'paid'))

    def test_two_agencies(self):
        picking, trucks = self._stored([
            {'transport_partner_id': self.meghna.id, 'transport_charge': 22000},
            {'transport_partner_id': self.dhaleshwari.id, 'transport_charge': 18000},
        ])
        wizard = self.env['sg.transport.bill.wizard'].browse(picking.action_sg_pay_transport()['res_id'])
        action = wizard.action_bill_and_pay()
        bills = trucks.transport_bill_id
        self.assertEqual(bills.partner_id, self.meghna | self.dhaleshwari)
        self.assertEqual(len(bills.landed_costs_ids), 2)
        self._pay(action)
        self.assertEqual(set(trucks.mapped('transport_state')), {'paid'})

    def test_missing_agency_and_left_out(self):
        """A truck without agency: refused, filled in the dialog, or left for later"""
        picking, trucks = self._stored([{}, {'transport_partner_id': self.meghna.id, 'transport_charge': 18000}])
        wizard = self.env['sg.transport.bill.wizard'].browse(picking.action_sg_pay_transport()['res_id'])
        with self.assertRaisesRegex(UserError, 'TR-0'):
            wizard.action_bill()
        wizard.line_ids = [Command.delete(wizard.line_ids[0].id)]
        wizard.action_bill()
        self.assertTrue(trucks[1].transport_bill_id)
        self.env.invalidate_all()
        self.assertEqual(picking.sg_transport_state, 'to_bill')
        wizard = self.env['sg.transport.bill.wizard'].browse(picking.action_sg_pay_transport()['res_id'])
        self.assertEqual(wizard.line_ids.truck_id, trucks[0])
        wizard.line_ids.write({'partner_id': self.dhaleshwari.id, 'charge': 9000})
        wizard.action_bill()
        self.assertEqual((trucks[0].transport_partner_id, trucks[0].transport_charge), (self.dhaleshwari, 9000))

    def test_truck_not_arrived_not_paid(self):
        def check(trucks):
            trucks[1].not_arrived = True
        picking, trucks = self._stored([
            {'transport_partner_id': self.meghna.id, 'transport_charge': 22000},
            {'transport_partner_id': self.meghna.id, 'transport_charge': 18000},
        ], check)
        wizard = self.env['sg.transport.bill.wizard'].browse(picking.action_sg_pay_transport()['res_id'])
        self.assertEqual(wizard.line_ids.truck_id, trucks[0])
