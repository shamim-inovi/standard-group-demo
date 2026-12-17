from datetime import timedelta

from odoo import fields
from odoo.fields import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestRfpManagerActivity(TransactionCase):
    """Besides their email, the Procurement Managers get an activity due in 3 days: to approve a
    submitted requisition, to accept a recommended quotation. Done by the decision."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # no CS approval here (test_cs_approval): a quotation is accepted without an approved CS
        cls.env['supplies.cs.approver'].search([]).active = False
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        purchase = cls.env.ref('purchase.group_purchase_user')
        officer_group = cls.env.ref('VendorBid.group_supplies_reviewer') | purchase
        manager_group = cls.env.ref('VendorBid.group_supplies_approver')
        # only these managers
        manager_group.sudo().user_ids = [Command.clear()]
        manager_group |= purchase
        cls.officer = Users.create({'name': 'Officer', 'login': 'act_officer', 'email': 'officer@example.com',
                                    'group_ids': [Command.set(officer_group.ids)]})
        cls.manager1, cls.manager2 = Users.create([
            {'name': 'Manager One', 'login': 'act_manager1', 'email': 'm1@example.com',
             'group_ids': [Command.set(manager_group.ids)]},
            {'name': 'Manager Two', 'login': 'act_manager2', 'email': 'm2@example.com',
             'group_ids': [Command.set(manager_group.ids)]},
        ])
        cls.approval = cls.env.ref('VendorBid.mail_activity_type_rfp_approval')
        cls.acceptance = cls.env.ref('VendorBid.mail_activity_type_rfp_acceptance')
        cls.product = cls.env['product.product'].create({'name': 'Liner'})
        cls.vendor = cls.env['res.partner'].create({'name': 'Mill', 'email': 'mill@example.com'})

    def _rfp(self, user):
        rfp = self.env['supplies.rfp'].with_user(user).create({
            'product_category_id': self.product.categ_id.id,
            'product_line_ids': [Command.create({'product_id': self.product.id, 'product_qty': 10})],
        })
        rfp.action_submit()
        return rfp

    def test_approval(self):
        rfp = self._rfp(self.officer)
        activities = rfp.activity_ids
        self.assertEqual(activities.user_id, self.manager1 | self.manager2)
        self.assertEqual(activities.activity_type_id, self.approval)
        self.assertEqual(set(activities.mapped('date_deadline')),
                         {fields.Date.context_today(rfp) + timedelta(days=3)})
        rfp.with_user(self.manager1).action_approve()
        self.assertFalse(rfp.activity_ids, "done by the approval")
        done = self.env['mail.message'].search([('model', '=', 'supplies.rfp'), ('res_id', '=', rfp.id),
                                                ('mail_activity_type_id', '=', self.approval.id)])
        self.assertEqual(len(done), 2)
        self.assertIn('Approved by Manager One', done[0].body)

    def test_maker_checker_and_back_to_draft(self):
        rfp = self._rfp(self.manager1)
        self.assertEqual(rfp.activity_ids.user_id, self.manager2, "not for who raised it")
        rfp.with_user(self.manager1).action_return_to_draft()
        self.assertFalse(rfp.activity_ids, "back to draft: no decision to take")

    def test_acceptance(self):
        rfp = self._rfp(self.officer)
        rfp.with_user(self.manager1).action_approve()
        quotation = self.env['purchase.order'].create({
            'partner_id': self.vendor.id, 'rfp_id': rfp.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_qty': 10, 'price_unit': 90})],
        })
        # the officer recommends it (from the requisition's quotations)
        quotation.sudo().score = 8  # scored before recommending
        quotation.with_user(self.officer).action_recommend_quotations()
        self.assertEqual(rfp.state, 'recommendation')
        self.assertEqual(rfp.activity_ids.activity_type_id, self.acceptance)
        self.assertEqual(rfp.activity_ids.user_id, self.manager1 | self.manager2)
        quotation.with_user(self.manager2).action_accept_quotation()
        self.assertEqual(rfp.state, 'accepted')
        self.assertFalse(rfp.activity_ids, "done by the acceptance")
