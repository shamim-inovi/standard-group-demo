from odoo.tests import TransactionCase, tagged
from odoo.tools.convert import convert_file


@tagged('post_install', '-at_install')
class TestApprovalStepsKept(TransactionCase):
    """The approval steps (CS, PO, import LC) belong to the user once installed: an update of the
    module neither brings back a deleted step nor resets a changed approver"""

    def test_update_keeps_the_users_steps(self):
        for model, file in (('supplies.cs.approver', 'pkg_cs_approval_data.xml'),
                            ('procurement.approval.step', 'pkg_import_lc_data.xml')):
            Step = self.env[model]
            data = self.env['ir.model.data'].search([('module', '=', 'standard_group_demo'), ('model', '=', model)])
            Step.browse(data.mapped('res_id')).exists().unlink()
            vals = {'name': 'Mine', 'user_id': self.env.ref('base.user_admin').id}
            if 'scope' in Step._fields:
                vals['scope'] = 'lc'
            mine = Step.create(vals)
            before = Step.with_context(active_test=False).search([])
            self.assertIn(mine, before)
            convert_file(self.env, 'standard_group_demo', 'data/%s' % file, {}, mode='update')
            self.assertEqual(Step.with_context(active_test=False).search([]), before, "no deleted step made again")
            # a new database still gets them
            convert_file(self.env, 'standard_group_demo', 'data/%s' % file, {}, mode='init')
            self.assertGreater(len(Step.search([])), len(before))
