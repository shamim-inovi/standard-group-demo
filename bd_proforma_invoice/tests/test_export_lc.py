from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, tagged

from .test_deemed_export_flow import _file
from .test_proforma_invoice import ProformaCommon


class ExportLcCommon(ProformaCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer.sale_type = 'deemed_export'
        # deliveries in one step (a database may deliver in 2 or 3: pick, pack, ship)
        cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)]).delivery_steps = 'ship_only'
        cls.pdf = _file('PDF')
        cls.png = _file('PNG')

    def _deliver(self, order, quantity, backorder=True):
        picking = order.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel'))
        picking.move_ids.write({'quantity': quantity, 'picked': True})
        if backorder:
            picking._action_done()
        else:
            picking.with_context(skip_backorder=True, picking_ids_not_to_backorder=picking.ids).button_validate()
        return picking

    def _record(self, orders, number, files=(), **vals):
        """Record Back-to-Back LC, as from the orders list"""
        action = orders.action_record_btb_lc()
        attachments = self.env['ir.attachment'].create([
            {'name': name, 'raw': content, 'res_model': 'sale.btb.lc.wizard', 'res_id': 0} for name, content in files])
        wizard = self.env['sale.btb.lc.wizard'].with_context(action['context']).create({
            'btb_lc_number': number, 'btb_lc_date': fields.Date.today(),
            'lc_attachment_ids': [Command.set(attachments.ids)], **vals})
        wizard.action_apply()
        return wizard


@tagged('post_install', '-at_install')
class TestExportLc(ExportLcCommon):
    """The Export LC record: opened with its orders, one per LC"""

    def test_opened_before_the_lc(self):
        order = self._order()
        self.assertFalse(order.export_lc_id, "a quotation without a PI waits for no LC")
        order.action_generate_pi()
        lc = order.export_lc_id
        self.assertTrue(lc)
        self.assertFalse(lc.lc_number)
        self.assertFalse(lc.lc_received)
        self.assertEqual(lc.partner_id, self.customer)
        self.assertEqual(lc.currency_id, order.currency_id)
        self.assertEqual(lc.company_id, self.company)
        self.assertIn(order.name, lc.display_name)
        order.action_confirm()
        self.assertEqual(order.export_lc_id, lc, "opened once")
        # confirmed without a PI: opened too; a local sale: never
        other = self._order()
        other.action_confirm()
        self.assertTrue(other.export_lc_id)
        self.assertNotEqual(other.export_lc_id, lc)
        local = self._order(partner_id=self.env['res.partner'].create({'name': 'Local Shop'}).id)
        local.action_confirm()
        self.assertFalse(local.export_lc_id)

    def test_empty_record_deleted(self):
        """Not needed any more (cancelled, a local sale) and nothing in it: deleted; else kept"""
        order = self._order()
        order.action_generate_pi()
        lc = order.export_lc_id
        order._action_cancel()
        self.assertFalse(lc.exists())
        order.action_draft()
        self.assertTrue(order.export_lc_id, "back to a quotation with its PI")
        lc = order.export_lc_id
        order.sale_type = 'local'
        self.assertFalse(lc.exists())
        order.sale_type = 'deemed_export'
        lc = order.export_lc_id
        lc.message_post(body="The buyer's bank opens it on Sunday", message_type='comment')
        order._action_cancel()
        self.assertTrue(lc.exists(), "a comment in its chatter: kept")
        # a quotation deleted: its empty record too
        other = self._order()
        other.action_generate_pi()
        lc = other.export_lc_id
        self.assertTrue(lc)
        other.unlink()
        self.assertFalse(lc.exists())

    def test_record_one_order(self):
        order = self._order(lc_expiry_date='2027-03-31', lc_tolerance=5)
        order.action_generate_pi()
        lc = order.export_lc_id
        wizard = self._record(order, 'BTB-0050', [('BTB-0050.pdf', bytes(self.pdf)), ('Amendment 1.pdf', b'%PDF-1.4 amendment')],
                              btb_lc_amount=8500)
        self.assertEqual(wizard.order_ids, order)
        self.assertEqual(order.export_lc_id, lc, "recorded on the record waiting for it")
        self.assertTrue(lc.lc_received)
        self.assertEqual(lc.display_name, 'BTB-0050')
        self.assertEqual((lc.lc_number, lc.lc_date, lc.amount), ('BTB-0050', fields.Date.today(), 8500))
        self.assertEqual((lc.lc_type, lc.tenor_days, lc.tenor_basis), ('usance', 120, 'challan'), "from the payment term")
        self.assertEqual(lc.opening_bank_id, self.customer_bank)
        self.assertEqual(lc.advising_bank_id, self.company_bank)
        self.assertEqual(str(lc.expiry_date), '2027-03-31')
        self.assertEqual(lc.tolerance, 5)
        self.assertEqual(bytes(lc.lc_file), bytes(self.pdf))
        self.assertEqual(lc.lc_filename, 'BTB-0050.pdf')
        self.assertEqual(sorted(lc.message_ids.attachment_ids.mapped('name')), ['Amendment 1.pdf', 'BTB-0050.pdf'])
        with self.assertRaises(UserError):
            lc.unlink()

    def test_master_pi_one_lc(self):
        """Two orders in one Master PI: one LC, recorded once for both"""
        first, second = self._order(), self._order()
        orders = first | second
        orders.action_generate_pi()
        waiting = orders.export_lc_id
        self.assertEqual(len(waiting), 2)
        orders.action_create_master_pi()
        lc = orders.export_lc_id
        self.assertEqual(len(lc), 1)
        self.assertEqual(waiting.exists(), lc)
        self.assertEqual(lc.order_ids, orders)
        self.assertEqual(lc.master_pi_id, orders.master_pi_id)
        self.assertEqual(orders.master_pi_id.export_lc_id, lc)
        self.assertEqual(lc.amount_total, sum(orders.mapped('amount_total')))
        self._record(second, 'BTB-0051')
        self.assertEqual(orders.export_lc_id, lc, "recorded from one order: for both")
        self.assertEqual(lc.lc_number, 'BTB-0051')
        with self.assertRaises(UserError):
            first.action_leave_export_lc()

    def test_joining(self):
        """An order joins the LC of another one; two different LCs stay apart"""
        first, second, third = self._order(), self._order(), self._order()
        (first | second | third).action_generate_pi()
        self._record(first, 'BTB-0060')
        lc = first.export_lc_id
        # the same number for this buyer (written another way): the same LC
        self._record(second, ' btb-0060', btb_lc_amount=17000)
        self.assertEqual(second.export_lc_id, lc)
        self.assertEqual(lc.amount, 17000)
        self._record(third, 'BTB-0061')
        self.assertNotEqual(third.export_lc_id, lc)
        with self.assertRaises(UserError):
            (first | third).action_create_master_pi()
        with self.assertRaises(ValidationError):
            third.export_lc_id.lc_number = 'BTB-0060'
        # out of the LC (no Master PI): it waits for its own
        second.action_leave_export_lc()
        self.assertNotEqual(second.export_lc_id, lc)
        self.assertFalse(second.export_lc_id.lc_received)
        self.assertEqual(lc.order_ids, first)

    def test_merge_keeps_files(self):
        """The waiting records of two orders merged: both files and both chatters kept"""
        first, second = self._order(), self._order()
        orders = first | second
        orders.action_generate_pi()
        keep, gone = first.export_lc_id, second.export_lc_id
        keep.write({'lc_file': self.pdf, 'lc_filename': 'a.pdf'})
        gone.write({'lc_file': self.png, 'lc_filename': 'b.png', 'expiry_date': '2027-05-31'})
        gone.message_post(body="Sent by courier", message_type='comment')
        orders.action_create_master_pi()
        self.assertEqual(orders.export_lc_id, keep)
        self.assertFalse(gone.exists())
        self.assertEqual(bytes(keep.lc_file), bytes(self.pdf))
        files = self.env['ir.attachment'].search([('res_model', '=', keep._name), ('res_id', '=', keep.id)])
        self.assertIn(bytes(self.png), [bytes(a.raw) for a in files])
        self.assertEqual(str(keep.expiry_date), '2027-05-31')
        self.assertIn("Sent by courier", ' '.join(str(m.body) for m in keep.message_ids))

    def test_search_filters(self):
        """Goods delivered but LC not received, expiry, buyer"""
        waiting, delivered, received = self._order(), self._order(), self._order()
        orders = waiting | delivered | received
        orders.action_confirm()
        self._deliver(delivered, 4000)
        self._deliver(received, 10000)
        self._record(received, 'BTB-0070', lc_expiry_date=fields.Date.today() + timedelta(days=10))
        lcs = orders.export_lc_id
        ExportLc = self.env['sale.export.lc']

        def found(domain):
            return ExportLc.search([('id', 'in', lcs.ids), *domain])
        self.assertEqual(found([('lc_received', '=', False), ('goods_delivered', '=', True)]), delivered.export_lc_id)
        self.assertEqual(found([('expiry_date', '>=', 'today'), ('expiry_date', '<=', 'today +30d')]), received.export_lc_id)
        self.assertEqual(found([('partner_id', 'child_of', self.customer.id)]), lcs)
        self.assertEqual(ExportLc.search([('display_name', 'ilike', delivered.name)]), delivered.export_lc_id)
        views = ExportLc.get_views([(False, 'list'), (False, 'form'), (False, 'search')])
        self.assertIn('delivered_no_lc', views['views']['search']['arch'])
        action = self.env.ref('bd_proforma_invoice.action_sale_export_lc')
        self.assertEqual(self.env.ref('bd_proforma_invoice.menu_sale_export_lc').action, action)

    def test_salesperson(self):
        """A salesperson records and reads an LC, and does not delete it"""
        user = self.env['res.users'].create({
            'name': 'Sales Test', 'login': 'export_lc_sales',
            'group_ids': [Command.set([self.env.ref('sales_team.group_sale_salesman').id])]})
        order = self._order(user_id=user.id)
        order.with_user(user).action_confirm()
        lc = order.with_user(user).export_lc_id
        self.assertEqual(lc.user_id, user)
        self._record(order.with_user(user), 'BTB-0080')
        self.assertEqual(lc.lc_number, 'BTB-0080')
        with self.assertRaises(Exception):
            lc.unlink()

    def test_links(self):
        """The Export LC smart button on the order and the Master PI; from the LC, its orders,
        PI, deliveries and invoices"""
        first, second = self._order(), self._order()
        orders = first | second
        orders.action_generate_pi()
        lc = first.export_lc_id
        self.assertEqual(lc.pi_count, 1)
        self.assertEqual(lc.action_view_pi()['res_id'], first.pi_version_ids.id, "one order: its own PI")
        orders.action_create_master_pi()
        orders.action_confirm()
        pi = orders.master_pi_id
        for record in (first, second, pi):
            self.assertFalse(record.export_lc_received)
            action = record.action_view_export_lc()
            self.assertEqual((action['res_model'], action['res_id']), ('sale.export.lc', lc.id))
        self.assertEqual(lc.action_view_pi()['res_id'], pi.id)
        self._record(pi.order_ids, 'BTB-0090')
        self.assertTrue(first.export_lc_received and second.export_lc_received and pi.export_lc_received)
        self._deliver(first, 4000)
        self._deliver(second, 10000)
        invoice = orders._create_invoices()
        self.assertEqual(len(invoice), 1, "consolidated")
        self.assertEqual((lc.order_count, lc.delivery_count, lc.invoice_count), (2, 3, 1))
        self.assertEqual(self.env['sale.order'].search(lc.action_view_orders()['domain']), orders)
        pickings = self.env['stock.picking'].search(lc.action_view_deliveries()['domain'])
        self.assertEqual(pickings, orders.picking_ids, "the backorder too")
        self.assertEqual(lc.action_view_invoices()['res_id'], invoice.id)

    def test_buttons_on_forms(self):
        """The LC's own fields are off the order's tab: the smart button, and Record Back-to-Back LC"""
        arch = self.env['sale.order'].get_views([(False, 'form')])['views']['form']['arch']
        self.assertIn('name="action_view_export_lc"', arch)
        self.assertIn('string="Record Back-to-Back LC"', arch)
        self.assertNotIn('Export / LC', arch)
        self.assertNotIn('btb_lc_number', arch)
        arch = self.env['sale.master.pi'].get_views([(False, 'form')])['views']['form']['arch']
        self.assertIn('name="action_view_export_lc"', arch)
        self.assertNotIn('btb_lc_number', arch)

    def test_master_pi_opens_the_lc(self):
        """Create Master PI opens the form of its LC: left as it is, or filled there"""
        orders = self._order(lc_expiry_date='2027-03-31', lc_tolerance=5) | self._order()
        action = orders.action_create_master_pi()
        lc = orders.export_lc_id
        self.assertEqual((action['res_model'], action['res_id'], action['view_mode']), ('sale.export.lc', lc.id, 'form'))
        self.assertEqual(lc.master_pi_id, orders.master_pi_id)
        Form(lc).save()  # no detail yet: nothing required
        self.assertFalse(lc.lc_received)
        # later, the same record by the smart button of the Master PI
        self.assertEqual(orders.master_pi_id.action_view_export_lc()['res_id'], lc.id)
        with Form(lc) as form:
            form.lc_number = 'BTB-0095'
            form.lc_date = fields.Date.today()
        self.assertTrue(lc.lc_received)
        self.assertEqual((lc.lc_type, lc.tenor_days, lc.tenor_basis), ('usance', 120, 'challan'), "from the payment term")
        self.assertEqual((lc.opening_bank_id, lc.advising_bank_id), (self.customer_bank, self.company_bank))
        self.assertEqual((str(lc.expiry_date), lc.tolerance), ('2027-03-31', 5))
        # local orders have no LC: the Master PI, as before
        shop = self.env['res.partner'].create({'name': 'Local Shop'})
        local = self._order(partner_id=shop.id) | self._order(partner_id=shop.id)
        self.assertEqual(local.action_create_master_pi()['res_model'], 'sale.master.pi')
