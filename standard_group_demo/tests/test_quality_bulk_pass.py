from lxml import etree

from odoo.fields import Command
from odoo.tests import TransactionCase, new_test_user, tagged

from .test_shipment import ShipmentCommon


@tagged('post_install', '-at_install')
class TestQualityBulkPass(TransactionCase):
    """Quality checks list > Pass Selected (or Actions > Pass): several checks at once. A measure in
    tolerance passes, outside fails, missing is left to do, with the reason"""

    def _check(self, xmlid, **vals):
        point = self.env.ref('standard_group_demo.%s' % xmlid)
        return self.env['quality.check'].create(dict(
            point_id=point.id, team_id=point.team_id.id, product_id=self.product.id, **vals))

    def setUp(self):
        super().setUp()
        self.product = self.env['product.product'].create({'name': 'Reel (bulk pass test)'})

    def test_bulk_pass(self):
        condition = self._check('pkg_quality_reel_condition')
        strength = self._check('pkg_quality_reel_strength')
        moisture_ok = self._check('pkg_quality_reel_moisture', measure=7.8)
        moisture_missing = self._check('pkg_quality_reel_moisture')  # 0 %: outside 6 to 9
        moisture_high = self._check('pkg_quality_reel_moisture', measure=11)
        moisture_low = self._check('pkg_quality_reel_moisture', measure=5.99)
        limits = self._check('pkg_quality_reel_moisture', measure=6) | self._check('pkg_quality_reel_moisture', measure=9)
        deviation = self._check('pkg_quality_reel_gsm')  # 0 %: as it should be
        done = self._check('pkg_quality_reel_condition')
        done.with_context(from_failure_form=True).do_fail()  # without the failure location wizard
        checks = condition | strength | moisture_ok | moisture_missing | moisture_high | moisture_low \
            | limits | deviation | done

        action = checks.action_sg_pass_selected()

        self.assertEqual((condition | strength | moisture_ok).mapped('quality_state'), ['pass'] * 3)
        self.assertEqual((limits | deviation).mapped('quality_state'), ['pass'] * 3)
        self.assertEqual(moisture_missing.quality_state, 'none', "no value: never passed")
        self.assertEqual((moisture_high | moisture_low).mapped('quality_state'), ['fail'] * 2)
        self.assertEqual(moisture_high.user_id, self.env.user)
        self.assertEqual(done.quality_state, 'fail', "a check done already is left as it is")
        self.assertEqual(condition.user_id, self.env.user)
        message = action['params']['message']
        self.assertIn('6 checks passed', message)
        self.assertIn('11.0 outside 6.0 to 9.0', message)
        for check in moisture_missing | moisture_high | moisture_low | done:
            self.assertIn(check.name, message)
        self.assertEqual(action['params']['type'], 'warning')

    def test_list_view(self):
        """The measure editable on the selected records, nothing else"""
        view = self.env.ref('quality_control.quality_check_view_tree')
        arch = etree.fromstring(self.env['quality.check'].get_view(view.id, 'list')['arch'])
        self.assertEqual(arch.get('multi_edit'), '1')
        self.assertIsNone(arch.get('editable'), "a click on a line still opens the check")
        measure, = arch.xpath('//field[@name="measure"]')
        self.assertIn("test_type != 'measure'", measure.get('readonly'))
        others = arch.xpath('//field[@name!="measure"]')
        self.assertTrue(others)
        self.assertEqual({node.get('readonly') for node in others} - {'1', 'True'}, set())
        self.assertTrue(arch.xpath('//header/button[@name="action_sg_pass_selected"]'))

    def test_action_on_the_list(self):
        action = self.env.ref('standard_group_demo.action_sg_quality_check_pass')
        self.assertEqual(action.binding_model_id.model, 'quality.check')
        self.assertEqual(action.binding_view_types, 'list')
        check = self._check('pkg_quality_reel_condition')
        result = action.with_context(active_model='quality.check', active_ids=check.ids, active_id=check.id).run()
        self.assertEqual(check.quality_state, 'pass')
        self.assertEqual(result['params']['type'], 'success')


@tagged('post_install', '-at_install')
class TestQualityReels(ShipmentCommon):
    """The reels of an import at WH/Quality Control, checked together"""

    def test_reels_passed_and_failed(self):
        """4 reels: the moisture of all of them entered at once, one of them too wet. It goes to
        WH/Rejected, the others to the storage"""
        ref = self.env.ref
        user = new_test_user(self.env, 'reel_inspector', groups='quality.group_quality_user,stock.group_stock_user')
        reel = ref('standard_group_demo.pkg_reel_liner_150_42')
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id, 'sg_cf_agent_id': ref('standard_group_demo.pkg_vendor_halishahar_cnf').id,
            'order_line': [Command.create({
                'product_id': reel.id, 'product_qty': 4000, 'uom_id': reel.uom_id.id, 'price_unit': 0.7})]})
        order.with_context(bond_limit_no_wizard=True).button_confirm()
        gate = self._to(order.picking_ids, self.gate)
        gate.sg_gate_truck_ids.action_check()
        wizard = self.env['sg.receipt.lot.wizard'].browse(gate.button_validate()['res_id'])
        wizard.line_ids.lot_count = 4
        wizard.action_assign_and_validate()
        qc = self._next(gate).with_user(user)
        checks = qc.check_ids
        self.assertEqual(len(checks), 20, "5 checks for each reel")
        moisture = checks.filtered(lambda c: c.test_type == 'measure' and c.tolerance_min == 6)
        self.assertEqual(len(moisture), 4)

        moisture.action_sg_pass_selected()
        self.assertEqual(set(moisture.mapped('quality_state')), {'none'}, "no measured value")
        moisture.write({'measure': 7.5})  # as the list does on several records
        wet = moisture[1]
        wet.measure = 9.5
        action = checks.action_sg_pass_selected()
        self.assertEqual((checks - wet).mapped('quality_state'), ['pass'] * 19)
        self.assertEqual(wet.quality_state, 'fail')
        self.assertIn(wet.lot_line_id.name, action['params']['message'])
        rejected = ref('standard_group_demo.pkg_location_qc_rejected')
        self.assertEqual(wet.failure_location_id, rejected)

        qc.button_validate()
        self.assertEqual(qc.state, 'done')
        self.assertTrue(qc.claim_quality_offered)
        lots = qc.move_line_ids.lot_id
        self.assertEqual(len(lots), 4)
        quants = self.env['stock.quant'].search([('lot_id', 'in', lots.ids), ('quantity', '>', 0)])
        bad = quants.filtered(lambda q: q.lot_id == wet.lot_line_id)
        self.assertEqual((bad.location_id, bad.quantity), (rejected, 1000))
        storage = self._next(qc)
        self.assertEqual((storage.move_line_ids.lot_id, storage.move_ids.product_uom_qty), (lots - bad.lot_id, 3000))
