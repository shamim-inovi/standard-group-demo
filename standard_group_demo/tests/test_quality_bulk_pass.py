from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestQualityBulkPass(TransactionCase):
    """Quality checks list > Actions > Pass: several checks passed at once, the ones that need a
    measure in tolerance (or are done already) left with the reason"""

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
        done = self._check('pkg_quality_reel_condition')
        done.with_context(from_failure_form=True).do_fail()  # without the failure location wizard
        checks = condition | strength | moisture_ok | moisture_missing | moisture_high | done

        action = checks.action_sg_pass_selected()

        self.assertEqual((condition | strength | moisture_ok).mapped('quality_state'), ['pass'] * 3)
        self.assertEqual((moisture_missing | moisture_high).mapped('quality_state'), ['none'] * 2)
        self.assertEqual(done.quality_state, 'fail', "a check done already is left as it is")
        self.assertEqual(condition.user_id, self.env.user)
        message = action['params']['message']
        self.assertIn('3 checks passed', message)
        for check in moisture_missing | moisture_high | done:
            self.assertIn(check.name, message)
        self.assertEqual(action['params']['type'], 'warning')

    def test_action_on_the_list(self):
        action = self.env.ref('standard_group_demo.action_sg_quality_check_pass')
        self.assertEqual(action.binding_model_id.model, 'quality.check')
        self.assertEqual(action.binding_view_types, 'list')
        check = self._check('pkg_quality_reel_condition')
        result = action.with_context(active_model='quality.check', active_ids=check.ids, active_id=check.id).run()
        self.assertEqual(check.quality_state, 'pass')
        self.assertEqual(result['params']['type'], 'success')
