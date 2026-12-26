from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import Form, new_test_user, tagged

from .test_shortage_account import ShortageCommon


@tagged('post_install', '-at_install')
class TestClaimResult(ShortageCommon):
    """The lost stock value, the settled amount and the net loss on the claim, in BDT"""

    def assertResult(self, claim, loss, settled, net):
        claim.invalidate_recordset()
        self.assertRecordValues(claim, [{'sg_loss_value': loss, 'sg_settled_value': settled, 'sg_net_loss': net}])

    def test_result(self):
        buyer = new_test_user(self.env, 'result_buyer', groups='purchase.group_purchase_manager')
        gate = self._short()
        claim = self._claim(gate).with_user(buyer)
        self.assertEqual(claim.company_currency_id, self.bdt)
        self.assertEqual(claim.sg_loss_move_ids, self._scraps(gate))
        self.assertResult(claim, 14640, 0, 14640)
        refund = self._settle(claim, 40, 'partial', post=False)
        accountant = self.env['account.move'].browse(refund.id)
        self.assertResult(claim, 14640, 4880, 9760)
        view = Form(claim)
        self.assertEqual((view.sg_net_loss, view.sg_credit_note_state), (9760, 'draft'))
        accountant.action_post()
        self.assertResult(claim, 14640, 4880, 9760)
        # the links
        action = claim.action_sg_view_loss_moves()
        self.assertEqual((action['res_model'], action['res_id']), ('stock.move', self._scraps(gate).id))
        self.env[action['res_model']].with_user(buyer).get_view(action['views'][0][0], 'form')
        action = claim.action_sg_view_credit_note()
        self.assertEqual((action['res_model'], action['res_id']), ('account.move', refund.id))
        # corrected or cancelled by the accountant: read again
        accountant.button_draft()
        accountant.invoice_line_ids.price_unit = 50
        self.assertResult(claim, 14640, 6100, 8540)
        accountant.button_cancel()
        self.assertResult(claim, 14640, 0, 14640)

    def test_transport_billed_later(self):
        """A landed cost on the shipment: the missing goods take their share of it, the claim follows"""
        gate = self._short()
        claim = self._claim(gate)
        self._settle(claim, 60)
        shipment = gate._sg_upstream_moves().filtered('is_in')
        service = self.env.ref('standard_group_demo.pkg_product_inbound_transport').product_variant_id
        cost = self.env['stock.landed.cost'].create({
            'picking_ids': [Command.set(shipment.picking_id.ids)],
            'cost_lines': [Command.create({'product_id': service.id, 'price_unit': 20000, 'split_method': 'by_quantity'})]})
        cost.button_validate()
        self.assertResult(claim, 14840, 7320, 7520)
        self.assertAlmostEqual(self.reel.total_value, 1449360 + 19800)
        self.assertEntry(self._scraps(gate).account_move_id, [(self.shortage, 14840, 0), (self.stock_account, 0, 14840)])
        self.assertEqual(self._balance(self.shortage), 7520)

    def test_hidden_from_the_supplier(self):
        """The supplier reads its claim, never our loss"""
        supplier = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Mill', 'login': 'result_mill', 'partner_id': self.vendor.id,
            'group_ids': [Command.set(self.env.ref('base.group_portal').ids)]})
        claim = self._claim(self._short())
        self.assertEqual(claim.with_user(supplier).read(['name'])[0]['name'], claim.name)
        for name in ('sg_loss_value', 'sg_settled_value', 'sg_net_loss', 'sg_loss_move_ids', 'sg_credit_note_state'):
            with self.assertRaises(AccessError):
                claim.with_user(supplier).read([name])

    def test_two_steps_short(self):
        """Short at the port and again at the gate: each claim shows its own loss"""
        order = self._import()
        self._bill(order)
        discharge = self._to(order.picking_ids, self.discharge)
        discharge.move_ids.quantity = 9900
        self._close(discharge, discharge.button_validate())
        first = self._claim(discharge)
        gate = self._gate(self._next(discharge))
        self._receive(gate, 9800)
        second = self._claim(gate)
        self.assertResult(first, 14640, 0, 14640)
        self.assertResult(second, 14640, 0, 14640)
        self.assertEqual(self._balance(self.shortage), 29280)

    def test_backorder_short_again(self):
        """The gate's backorder closed short in its turn: the loss is the first transfer's claim too"""
        order = self._import()
        self._bill(order)
        gate = self._receive(self._gate(order.picking_ids), 5000, backorder=True)
        backorder = self.env['stock.picking'].search([('backorder_id', '=', gate.id)])
        backorder.move_ids.quantity = 4900
        self._close(backorder, backorder.button_validate())
        claim = self._claim(gate)
        self.assertEqual(claim.sg_loss_move_ids, self._scraps(backorder))
        self.assertResult(claim, 14640, 0, 14640)
