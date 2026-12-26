import hashlib
import importlib.util

from odoo.tests import tagged
from odoo.tools import file_path

from .test_export_lc import ExportLcCommon

OLD_COLUMNS = {
    'btb_lc_number': 'varchar', 'btb_lc_date': 'date', 'btb_lc_amount': 'numeric', 'btb_lc_filename': 'varchar',
    'ud_filename': 'varchar', 'up_filename': 'varchar', 'up_number': 'varchar', 'up_date': 'date',
    'export_stage': 'varchar', 'export_status': 'varchar', 'export_sent_date': 'date', 'amendment_reason': 'text',
    'acceptance_date': 'date', 'maturity_date': 'date', 'export_documents_id': 'integer',
}


@tagged('post_install', '-at_install')
class TestExportLcMigration(ExportLcCommon):
    """The LC data stored on the sales orders before 20.0.1.18.0, moved to the Export LC records"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        path = file_path('bd_proforma_invoice/migrations/20.0.1.19.0/post-migrate.py')
        spec = importlib.util.spec_from_file_location('export_lc_move', path)
        cls.move = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.move)
        for name, column_type in OLD_COLUMNS.items():
            cls.env.cr.execute('ALTER TABLE sale_order ADD COLUMN IF NOT EXISTS "%s" %s' % (name, column_type))

    def _old(self, order, files=None, **values):
        """Write what the old version stored on the order"""
        self.env.flush_all()
        if values:
            self.env.cr.execute(
                'UPDATE sale_order SET %s WHERE id = %%s' % ', '.join('"%s" = %%s' % name for name in values),
                [*values.values(), order.id])
        for name, content in (files or {}).items():
            self.env['ir.attachment'].create({
                'name': name, 'res_model': 'sale.order', 'res_id': order.id, 'res_field': name, 'raw': content})

    def _migrate(self):
        self.env.flush_all()
        self.move.migrate(self.env.cr, '20.0.1.15.0')
        self.env.invalidate_all()

    def _without_lc(self, orders):
        """As the old version left them: no Export LC record"""
        lcs = orders.export_lc_id
        orders.with_context(export_lc_joining=True).export_lc_id = False
        lcs.with_context(export_lc_merged=True).unlink()

    def _contents(self, lc):
        attachments = self.env['ir.attachment'].search([
            ('res_model', '=', lc._name), ('res_id', '=', lc.id),
            ('res_field', 'in', [False, 'lc_file', 'ud_file', 'up_file'])])
        return [bytes(a.raw) for a in attachments]

    def test_two_orders_one_lc(self):
        """Two orders of one Master PI: one LC; what differs is kept, and to be checked"""
        first, second = self._order(), self._order()
        orders = first | second
        orders.action_create_master_pi()
        orders.action_confirm()
        self._without_lc(orders)
        self._old(first, {'btb_lc_file': b'%PDF first', 'ud_file': b'%PDF ud'}, btb_lc_number='LC-12', btb_lc_date='2026-12-01',
                  btb_lc_amount=17000, btb_lc_filename='lc.pdf', export_stage='sent', export_status='sent',
                  export_sent_date='2026-12-20')
        self._old(second, {'btb_lc_file': b'%PDF second', 'ud_file': b'%PDF ud', 'up_file': b'%PDF up'},
                  btb_lc_number='lc 12', btb_lc_date='2026-12-01', btb_lc_amount=17500, export_status='pending')
        self._migrate()
        lc = orders.export_lc_id
        self.assertEqual(len(lc), 1)
        self.assertEqual(lc.order_ids, orders)
        self.assertEqual(lc.master_pi_id, orders.master_pi_id)
        self.assertEqual((lc.lc_number, str(lc.lc_date), lc.amount), ('LC-12', '2026-12-01', 17000))
        self.assertEqual(lc.lc_filename, 'lc.pdf')
        self.assertEqual((bytes(lc.lc_file), bytes(lc.ud_file), bytes(lc.up_file)), (b'%PDF first', b'%PDF ud', b'%PDF up'))
        contents = self._contents(lc)
        self.assertIn(b'%PDF second', contents, "the other LC copy, beside the first")
        self.assertEqual(contents.count(b'%PDF ud'), 1, "the same file once")
        self.assertFalse(lc.export_stage, "one order was not sent: the LC is not shown as sent")
        self.assertEqual(lc.export_status, 'pending')
        note = ' '.join(str(m.body) for m in lc.message_ids)
        for text in ('17500.00', '2026-12-20', first.name, second.name):
            self.assertIn(text, note)
        self.assertIn('Check the LC', ' '.join(filter(None, lc.activity_ids.mapped('summary'))))
        # the safety copy: nothing taken off the orders
        self.env.cr.execute("SELECT btb_lc_number, btb_lc_amount FROM sale_order WHERE id = %s", [second.id])
        self.assertEqual(self.env.cr.fetchone(), ('lc 12', 17500))
        self.assertEqual(self.env['ir.attachment'].search_count([
            ('res_model', '=', 'sale.order'), ('res_id', 'in', orders.ids), ('res_field', 'in', ['btb_lc_file', 'ud_file', 'up_file'])]), 5)

    def test_groups(self):
        """The same LC number of one buyer: one LC; of another buyer: another; no LC data: one that
        waits when the order needs it"""
        other_buyer = self.env['res.partner'].create({'name': 'Other Garments', 'sale_type': 'deemed_export'})
        first, second, third, waiting, quotation = orders = self.env['sale.order'].concat(
            self._order(), self._order(), self._order(partner_id=other_buyer.id), self._order(), self._order())
        waiting.action_confirm()
        self._without_lc(orders)
        self._old(first, btb_lc_number='LC-1')
        self._old(second, btb_lc_number='lc-1 ', export_stage='accepted', export_status='accepted',
                  acceptance_date='2026-12-05', maturity_date='2027-02-01')
        self._old(third, btb_lc_number='LC-1')
        self._migrate()
        self.assertEqual(first.export_lc_id, second.export_lc_id)
        self.assertNotEqual(third.export_lc_id, first.export_lc_id)
        self.assertTrue(waiting.export_lc_id)
        self.assertFalse(waiting.export_lc_id.lc_received)
        self.assertFalse(quotation.export_lc_id)

    def test_status_and_dates_kept(self):
        order = self._order()
        order.action_confirm()
        self._without_lc(order)
        self._old(order, btb_lc_number='LC-9', export_stage='accepted', export_status='accepted',
                  export_sent_date='2026-12-02', acceptance_date='2026-12-05', maturity_date='2027-02-01')
        self._migrate()
        lc = order.export_lc_id
        self.assertEqual(lc.export_status, 'accepted')
        self.assertEqual([str(lc[name]) for name in ('export_sent_date', 'acceptance_date', 'maturity_date')],
                         ['2026-12-02', '2026-12-05', '2027-02-01'], "the maturity as it was, not counted again")
        self.assertFalse(lc.activity_ids)

    def test_stops_when_something_is_missing(self):
        """A file that did not reach its LC: the move stops, so the update keeps nothing of it"""
        order = self._order()
        self._old(order, {'btb_lc_file': b'%PDF lost'}, btb_lc_number='LC-X')
        self.env.flush_all()
        original = self.move.ExportLcMove._move

        def lose_file(mover, orders):
            lc = original(mover, orders)
            lc.lc_file = False
            return lc
        self.patch(self.move.ExportLcMove, '_move', lose_file)
        with self.assertRaisesRegex(ValueError, 'LC Copy is not on the LC'), self.env.cr.savepoint():
            self.move.migrate(self.env.cr, '20.0.1.15.0')

    def test_file_lost_before(self):
        """A file the store had lost already does not stop the update: it is named in the chatter"""
        order = self._order()
        self._old(order, {'ud_file': b'%PDF gone'}, btb_lc_number='LC-Y')
        self.env.cr.execute("UPDATE ir_attachment SET checksum = %s WHERE res_model = 'sale.order' AND res_id = %s AND res_field = 'ud_file'",
                            [hashlib.sha1(b'other').hexdigest(), order.id])
        self._migrate()
        self.assertFalse(order.export_lc_id.ud_file)
        self.assertIn('already missing', ' '.join(str(m.body) for m in order.export_lc_id.message_ids))
