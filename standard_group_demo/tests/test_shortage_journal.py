from datetime import date, timedelta

from odoo.tests import Form, tagged

from .test_shortage_account import ShortageCommon


@tagged('post_install', '-at_install')
class TestShortageJournal(ShortageCommon):
    """Every journal entry of a shortage: 10,000 kg billed at 1.20 USD (12,000 USD, 1,464,000 BDT),
    9,900 kg received, 100 kg missing (120 USD, 14,640 BDT)"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.last_entry = cls.env['account.move'].search([], order='id desc', limit=1).id or 0

    def _entries(self):
        """Every entry made since the test began, posted or not"""
        return self.env['account.move'].search([('id', '>', self.last_entry)], order='id')

    def _booked(self, account):
        return sum(self._entries().line_ids.filtered(lambda l: l.account_id == account and l.parent_state == 'posted').mapped('balance'))

    def assertCase(self, claim, recovered, net, exchange=None, value=1449360.0, loss=14640.0, bill=1464000.0):
        """The bill, the loss and the credit note (and Odoo's exchange entry, when it matches the credit
        note with the bill at another rate): no other entry, no other line. The account ends at the net
        loss, the claim shows it, and the 9,900 kg keep their value"""
        claim.invalidate_recordset()
        expected = [
            [(self.stock_account, bill, 0), (self.payable, 0, bill)],
            [(self.shortage, loss, 0), (self.stock_account, 0, loss)],
        ]
        if recovered:
            expected.append([(self.payable, recovered, 0), (self.shortage, 0, recovered)])
        if exchange:
            expected.append(exchange)
        entries = self._entries()
        self.assertEqual(len(entries), len(expected), entries.mapped('name'))
        for entry, lines in zip(entries, expected):
            self.assertEntry(entry, lines)
        self.assertAlmostEqual(self._balance(self.shortage), net, 2)
        self.assertAlmostEqual(self._booked(self.stock_account), value, 2, "the books and the stock agree")
        owed = sum(debit - credit for lines in expected for account, debit, credit in lines if account == self.payable)
        self.assertAlmostEqual(self._booked(self.payable), owed, 2)
        self.assertEqual(self._booked(self.clearing), 0)
        self.assertAlmostEqual(self.reel.total_value, value, 2)
        self.assertEqual(self.reel.qty_available, 9900)
        self.assertRecordValues(claim, [{'sg_loss_value': loss, 'sg_settled_value': recovered, 'sg_net_loss': net}])

    def test_full_recovery(self):
        """No tolerance on the order: 120 USD claimed and paid, the account ends at 0"""
        claim = self._claim(self._short(tolerance=0))
        self.assertEqual((claim.amount_total, claim.amount_claimable), (120, 120))
        self._settle(claim, 120)
        self.assertCase(claim, recovered=14640, net=0)

    def test_full_recovery_above_the_tolerance(self):
        """0.5 % tolerated (50 kg): 60 of the 120 USD are claimable. The supplier pays 120 all the
        same: 0"""
        claim = self._claim(self._short())
        self.assertEqual((claim.amount_total, claim.amount_claimable), (120, 60))
        claim._register_reply('propose', 120, 'All of it')
        self._settle(claim, 120)
        self.assertCase(claim, recovered=14640, net=0)

    def test_claimed_net_of_the_tolerance(self):
        """The usual claim, paid in full: the tolerated 50 kg (60 USD) stay a loss"""
        claim = self._claim(self._short())
        self._settle(claim, claim.amount_claimable)
        self.assertCase(claim, recovered=7320, net=7320)

    def test_full_recovery_at_another_rate(self):
        """Bought at 122, settled at 125 or 120 BDT per USD: only the exchange difference is left, and
        Odoo's exchange entry (the credit note matched with the bill) is its opposite"""
        yesterday = date.today() - timedelta(days=1)
        exchange_loss, exchange_gain = self.company.expense_currency_exchange_account_id, self.company.income_currency_exchange_account_id
        for rate, recovered, net, exchange in (
                (125, 15000, -360, [(exchange_loss, 360, 0), (self.payable, 0, 360)]),
                (120, 14400, 240, [(self.payable, 240, 0), (exchange_gain, 0, 240)])):
            with self.subTest(rate=rate), self.env.cr.savepoint() as savepoint:
                claim = self._claim(self._short(tolerance=0, bill_day=yesterday))
                self._rate(rate)
                self._settle(claim, 120)
                self.assertCase(claim, recovered=recovered, net=net, exchange=exchange)
                savepoint.rollback()
                self.env.invalidate_all()
                self.env.cr.cache.pop('res.currency.rate.values', None)

    def test_partial(self):
        """120 USD missing, 40 settled: 80 USD (9,760 BDT) lost"""
        claim = self._claim(self._short())
        claim._register_reply('propose', 40, 'A third')
        refund = self._settle(claim, 40, 'partial')
        self.assertEqual((refund.amount_total, refund.currency_id), (40, self.usd))
        self.assertCase(claim, recovered=4880, net=9760)
        self.assertAlmostEqual(claim.sg_net_loss / 122, 80)

    def test_rejected(self):
        """Nothing recovered: the full value stays a loss, no credit note"""
        claim = self._claim(self._short())
        claim._register_reply('reject', comment='Weighed in full at the port')
        wizard = Form(self.env['purchase.supplier.claim.settle'].with_context(default_claim_id=claim.id))
        wizard.settlement_type, wizard.comment = 'rejected', 'Accepted'
        wizard.save().action_confirm()
        self.assertEqual((claim.state, claim.settled_amount), ('rejected', 0))
        self.assertFalse(claim.credit_note_id)
        self.assertCase(claim, recovered=0, net=14640)

    def test_replacement(self):
        """Settled with goods: no credit note, the loss stays"""
        claim = self._claim(self._short())
        claim._settle('replacement')
        self.assertCase(claim, recovered=0, net=14640)

    def test_draft_credit_note(self):
        """Nothing reaches the account before the credit note is confirmed"""
        claim = self._claim(self._short())
        refund = self._settle(claim, 40, post=False)
        self.assertEqual((refund.state, self._balance(self.shortage)), ('draft', 14640))
        refund.action_post()
        self.assertCase(claim, recovered=4880, net=9760)

    def test_stock_value_through_the_steps(self):
        """The 9,900 kg: 146.40 BDT per kg at the gate, after the claim and once stored, no entry on
        the way"""
        gate = self._short(tolerance=0)
        cost = self.reel.standard_price
        self.assertAlmostEqual(cost, 146.4)
        claim = self._claim(gate)
        self._settle(claim, 120)
        picking = gate
        while following := self._next(picking):
            picking = self._done(following)
            self.assertAlmostEqual(self.reel.total_value, 1449360)
        self.assertEqual(picking.location_dest_id, self.env.ref('stock.warehouse0').lot_stock_id)
        self.assertAlmostEqual(self.reel.standard_price, cost)
        self.assertCase(claim, recovered=14640, net=0)

    def test_billed_after_the_gate(self):
        """The bill comes after the shortage, at another rate: the goods, the loss and its entry take
        the bill's value"""
        yesterday = date.today() - timedelta(days=1)
        self._rate(124, yesterday)
        self._rate(122)
        order = self._import(tolerance=0)
        gate = self._receive(self._gate(order.picking_ids), 9900)
        self.assertEntry(self._entries(), [(self.shortage, 14640, 0), (self.stock_account, 0, 14640)])
        bill = self._bill(order, yesterday)
        self.assertEntry(bill, [(self.stock_account, 1488000, 0), (self.payable, 0, 1488000)])
        self.assertEntry(self._scraps(gate).account_move_id, [(self.shortage, 14880, 0), (self.stock_account, 0, 14880)])
        self.assertAlmostEqual(self.reel.total_value, 1473120)
        claim = self._claim(gate)
        refund = self._settle(claim, 120)
        self.assertEntry(refund, [(self.payable, 14640, 0), (self.shortage, 0, 14640)])
        self.assertAlmostEqual(self._balance(self.shortage), 240)
        self.assertAlmostEqual(self._booked(self.stock_account), 1473120)
        self.assertEqual(self._entries() - bill - refund - self._scraps(gate).account_move_id,
                         self._entries().filtered(lambda m: m.journal_id == self.company.currency_exchange_journal_id))

    def test_two_products(self):
        """Two products short on one claim: a credit note line each, on the account"""
        other = self.reel.copy({'name': 'Second reel (shortage test)', 'purchase_method': 'purchase'})
        ton = self.env.ref('uom.product_uom_ton').id
        order = self._order(order_line=[(0, 0, {
            'product_id': product.id, 'product_qty': 10, 'uom_id': ton, 'price_unit': price})
            for product, price in ((self.reel, 1200), (other, 600))])
        order.claim_tolerance = 0
        self._bill(order)
        gate = self._receive(self._gate(order.picking_ids), 9900)
        self.assertEqual(self._balance(self.shortage), 21960)
        claim = self._claim(gate)
        self.assertEqual(claim.sg_loss_value, 21960)
        refund = self._settle(claim, 100)
        self.assertEntry(refund, [(self.payable, 12200, 0), (self.shortage, 0, 8133.74), (self.shortage, 0, 4066.26)])
        self.assertAlmostEqual(claim.sg_net_loss, 9760)
        self.assertAlmostEqual(self._balance(self.shortage), 9760)

    def test_older_stock_at_another_price(self):
        """Odoo's FIFO: the missing goods leave at the price of the oldest stock (1.00 USD, 122 BDT per
        kg), whatever shipment they are missing from. A full recovery leaves the difference between the
        two prices on the account; the stock value and the books still agree"""
        old = self._import(qty=5, price=1000)
        self._bill(old)
        self._done(old.picking_ids)
        gate = self._short(tolerance=0)
        self.assertEntry(self._scraps(gate).account_move_id, [(self.shortage, 12200, 0), (self.stock_account, 0, 12200)])
        claim = self._claim(gate)
        self._settle(claim, 120)
        self.assertRecordValues(claim, [{'sg_loss_value': 12200, 'sg_settled_value': 14640, 'sg_net_loss': -2440}])
        self.assertAlmostEqual(self._balance(self.shortage), -2440)
        self.assertAlmostEqual(self.reel.total_value, 610000 + 1464000 - 12200)
        self.assertAlmostEqual(self._booked(self.stock_account), self.reel.total_value)
