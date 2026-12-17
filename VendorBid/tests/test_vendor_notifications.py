from odoo.fields import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestVendorNotifications(TransactionCase):
    """The vendors are told when they need not wait: the requisition deleted (those who quoted and
    those only invited), another vendor's quotation accepted (sorry, not this time)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # no CS approval here (test_cs_approval): a quotation is accepted without an approved CS
        cls.env['supplies.cs.approver'].search([]).active = False
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        purchase = cls.env.ref('purchase.group_purchase_user')
        officer_group = cls.env.ref('VendorBid.group_supplies_reviewer') | purchase
        manager_group = cls.env.ref('VendorBid.group_supplies_approver') | purchase
        cls.officer = Users.create({'name': 'Officer', 'login': 'vn_officer', 'email': 'officer@example.com',
                                    'group_ids': [Command.set(officer_group.ids)]})
        cls.manager = Users.create({'name': 'Manager', 'login': 'vn_manager', 'email': 'manager@example.com',
                                    'group_ids': [Command.set(manager_group.ids)]})
        cls.category = cls.env['product.category'].create({'name': 'Kraft Paper VN'})
        cls.product = cls.env['product.product'].create({'name': 'Liner', 'categ_id': cls.category.id})
        portal = cls.env.ref('base.group_portal')
        cls.vendors = cls.env['res.partner']
        for key in ('a', 'b', 'c'):
            partner = cls.env['res.partner'].create({
                'name': f'Mill {key.upper()}', 'email': f'mill_{key}@example.com',
                'supplier_rank': 1, 'product_category_id': cls.category.id,
            })
            Users.create({'name': partner.name, 'login': f'mill_{key}@example.com', 'partner_id': partner.id,
                          'group_ids': [Command.set(portal.ids)]})
            cls.vendors |= partner

    def _approved_rfp(self):
        rfp = self.env['supplies.rfp'].with_user(self.officer).create({
            'product_category_id': self.category.id,
            'product_line_ids': [Command.create({'product_id': self.product.id, 'product_qty': 10})],
        })
        rfp.action_submit()
        rfp.with_user(self.manager).action_approve()
        return rfp

    def _quote(self, rfp, vendor, price):
        return self.env['purchase.order'].create({
            'partner_id': vendor.id, 'rfp_id': rfp.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_qty': 10, 'price_unit': price})],
        })

    def _mails(self, subject_part):
        return self.env['mail.mail'].search([('subject', 'ilike', subject_part)])

    def test_delete_tells_quoted_and_invited(self):
        rfp = self._approved_rfp()
        number = rfp.rfp_number
        self._quote(rfp, self.vendors[0], 90)
        rfp.unlink()
        cancelled = self._mails(f'{number} withdrawn: your quotation')
        self.assertEqual(cancelled.mapped('email_to'), ['mill_a@example.com'])
        invited = self._mails(f'Requisition {number} withdrawn').filtered(lambda m: 'your quotation' not in m.subject)
        self.assertEqual(sorted(invited.mapped('email_to')), ['mill_b@example.com', 'mill_c@example.com'],
                         "the invited vendors who did not quote")
        self.assertIn('please do not send a quotation', invited[0].body_html)

    def test_draft_delete_tells_nobody(self):
        rfp = self.env['supplies.rfp'].with_user(self.officer).create({
            'product_category_id': self.category.id,
            'product_line_ids': [Command.create({'product_id': self.product.id, 'product_qty': 10})],
        })
        number = rfp.rfp_number
        rfp.unlink()
        self.assertFalse(self._mails(f'{number} withdrawn'), "never announced to the vendors")

    def test_accept_tells_the_others(self):
        rfp = self._approved_rfp()
        winner = self._quote(rfp, self.vendors[0], 90)
        loser = self._quote(rfp, self.vendors[1], 95)
        winner.sudo().score = 8  # scored before recommending
        winner.with_user(self.officer).action_recommend_quotations()
        winner.with_user(self.manager).action_accept_quotation()
        self.assertEqual(loser.state, 'cancel')
        sorry = self._mails('was not selected')
        self.assertEqual(sorry.mapped('email_to'), ['mill_b@example.com'])
        self.assertIn(loser.name, sorry.subject)
        self.assertIn('not going with your offer this time', sorry.body_html)
