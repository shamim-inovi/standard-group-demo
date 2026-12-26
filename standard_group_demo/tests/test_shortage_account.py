from datetime import date, timedelta

from odoo.tests import Form, tagged

from .test_import_missing import ImportMissingCommon


class ShortageCommon(ImportMissingCommon):
    """10 t of the real paper reel (FIFO, perpetual valuation) at 1,200 USD per ton, 122 BDT per USD:
    1.20 USD or 146.40 BDT per kg, billed in full, on one truck of 10 reels"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.company = env.ref('base.main_company')
        cls.usd, cls.bdt = env.ref('base.USD'), env.ref('base.BDT')
        cls.assertTrue(cls, cls.company.currency_id == cls.bdt and cls.company.chart_template == 'bd')
        env['res.currency.rate'].search([('currency_id', '=', cls.usd.id)]).unlink()
        cls._rate(122, date(2026, 1, 1))
        # its own product: no older stock, whatever the database holds
        cls.reel = env.ref('standard_group_demo.pkg_product_paper_reel').product_variant_id.copy({
            'name': 'Paper reel (shortage test)', 'purchase_method': 'purchase'})
        cls.reel.categ_id = env.ref('standard_group_demo.pkg_product_paper_reel').categ_id
        cls.currency = cls.usd
        cls.claim_product = env.ref('standard_group_demo.pkg_product_shortage_claim').product_variant_id
        cls.shortage = env['account.account'].create({
            'name': 'Shortage (test)', 'code': '829990', 'account_type': 'expense_other'})
        cls.company.sg_shortage_account_id = cls.shortage

        def account(code):
            return env['account.account'].search([('code', '=', code), ('company_ids', 'in', cls.company.id)])
        cls.stock_account, cls.payable, cls.clearing = account('115300'), account('211010'), account('610010')

    @classmethod
    def _rate(cls, bdt, day=None):
        """1 USD = bdt, from this day (today): Odoo 20 uses a rate from the day after its date"""
        cls.env['res.currency.rate'].create({
            'currency_id': cls.usd.id, 'company_id': cls.company.id, 'name': (day or date.today()) - timedelta(days=1),
            'rate': 1 / bdt})

    def _import(self, qty=10, price=1200, tolerance=None):
        order = self._order(order_line=[(0, 0, {
            'product_id': self.reel.id, 'product_qty': qty, 'uom_id': self.env.ref('uom.product_uom_ton').id, 'price_unit': price})])
        self.assertEqual(order.amount_total, qty * price)
        if tolerance is not None:
            order.claim_tolerance = tolerance
        return order

    def _bill(self, order, day=None):
        order.action_create_invoice()
        bill = order.invoice_ids.filtered(lambda m: m.move_type == 'in_invoice')
        bill.invoice_date = bill.date = day or date.today()
        bill.action_post()
        return bill

    def _gate(self, picking):
        release = self._to(picking, self.release)
        wizard = self.env['sg.release.truck.wizard'].browse(release.button_validate()['res_id'])
        wizard.truck_number = 'SHORT-1'
        wizard.line_ids.reels = 10
        wizard.action_validate()
        return self._next(release)

    def _claim(self, gate, submit=True):
        claim = self.env['purchase.supplier.claim'].browse(gate.action_create_shortage_claim()['res_id'])
        if submit:
            claim.action_submit()
        return claim

    def _settle(self, claim, amount, settlement_type='credit_note', post=True):
        wizard = Form(self.env['purchase.supplier.claim.settle'].with_context(default_claim_id=claim.id))
        wizard.settlement_type = settlement_type
        wizard.amount = amount
        wizard.save().action_confirm()
        if post:
            claim.credit_note_id.action_post()
        return claim.credit_note_id

    def _short(self, received=9900, bill_day=None, **vals):
        """Billed and received short: the gate"""
        order = self._import(**vals)
        self._bill(order, bill_day)
        return self._receive(self._gate(order.picking_ids), received)

    def assertEntry(self, move, lines):
        """Every line of a posted entry: (account, debit, credit) in BDT"""
        self.assertEqual(move.state, 'posted')
        self.assertEqual(
            sorted((l.account_id.code, round(l.debit, 2), round(l.credit, 2)) for l in move.line_ids),
            sorted((account.code, debit, credit) for account, debit, credit in lines))

    def _balance(self, account):
        return sum(self.env['account.move.line'].search(
            [('account_id', '=', account.id), ('parent_state', '=', 'posted')]).mapped('balance'))


@tagged('post_install', '-at_install')
class TestShortageAccount(ShortageCommon):
    """The account of the goods missing on an import and of their credit note"""

    def test_setup(self):
        """The install's account, on both; the setting writes both; the setup never overwrites"""
        location = self.missing
        product = self.claim_product.product_tmpl_id
        self.assertEqual(location.valuation_account_id, self.shortage)
        self.assertEqual(product.property_account_expense_id, self.shortage)
        self.company._sg_setup_shortage_account()
        self.assertEqual((location.valuation_account_id, product.property_account_expense_id), (self.shortage, self.shortage))
        # the accountant's Loss Account given before this change: the product follows it
        product.property_account_expense_id = False
        self.company._sg_setup_shortage_account()
        self.assertEqual(product.property_account_expense_id, self.shortage)
        # none at all: the account made once, next to Write Off Inventory
        location.valuation_account_id = product.property_account_expense_id = False
        self.company._sg_setup_shortage_account()
        account = location.valuation_account_id
        self.assertEqual((account.name, account.account_type), ('Import Shortage and Claims', 'expense_other'))
        self.assertEqual(product.property_account_expense_id, account)
        location.valuation_account_id = product.property_account_expense_id = False
        self.company._sg_setup_shortage_account()
        self.assertEqual(location.valuation_account_id, account, "not made twice")
        # Settings > Purchase
        settings = self.env['res.config.settings'].create({})
        self.assertEqual(settings.sg_shortage_account_id, account)
        settings.sg_shortage_account_id = self.shortage
        settings.execute()
        self.assertEqual((location.valuation_account_id, product.property_account_expense_id), (self.shortage, self.shortage))
        # two accounts on purpose stay two when the settings are saved for something else
        product.property_account_expense_id = self.clearing
        settings = self.env['res.config.settings'].create({'claim_tolerance': 0.7})
        settings.execute()
        self.assertEqual((location.valuation_account_id, product.property_account_expense_id), (self.shortage, self.clearing))

    def test_loss_and_credit_note(self):
        gate = self._short()
        loss = self._scraps(gate).account_move_id
        self.assertEntry(loss, [(self.shortage, 14640, 0), (self.stock_account, 0, 14640)])
        refund = self._settle(self._claim(gate), 60)
        self.assertEntry(refund, [(self.payable, 7320, 0), (self.shortage, 0, 7320)])
        line = refund.invoice_line_ids
        self.assertEqual((line.product_id, line.price_unit, line.tax_ids), (self.claim_product, 60, self.env['account.tax']))
        self.assertIn(self.reel.display_name, line.name)
        self.assertEqual(self._balance(self.shortage), 7320)

    def test_account_changed(self):
        """Changed by the accountant: what is booked stays, the credit note follows its loss, a new
        shortage takes the new account; two different accounts are respected"""
        first, second = self._short(), self._short()
        new = self.shortage.copy({'name': 'Other choice', 'code': '829991'})
        self.company.sg_shortage_account_id = new
        self.assertEntry(self._scraps(first).account_move_id, [(self.shortage, 14640, 0), (self.stock_account, 0, 14640)])
        self.assertEntry(self._settle(self._claim(first), 60), [(self.payable, 7320, 0), (self.shortage, 0, 7320)])
        third = self._short()
        self.assertEntry(self._scraps(third).account_move_id, [(new, 14640, 0), (self.stock_account, 0, 14640)])
        self.assertEntry(self._settle(self._claim(third), 60), [(self.payable, 7320, 0), (new, 0, 7320)])
        self.claim_product.product_tmpl_id.property_account_expense_id = self.clearing
        self.assertEntry(self._settle(self._claim(second), 60), [(self.payable, 7320, 0), (self.clearing, 0, 7320)])

    def test_recorded_before(self):
        """Missing goods recorded without a Loss Account (no entry), claimed after: the credit note
        where it was, nothing booked for the old loss"""
        self.missing.valuation_account_id = False
        gate = self._short()
        claim = self._claim(gate)
        self.company.sg_shortage_account_id = self.shortage
        self.assertFalse(self._scraps(gate).account_move_id)
        self.assertEntry(self._settle(claim, 60), [(self.payable, 7320, 0), (self.clearing, 0, 7320)])
        self.assertEqual(self._balance(self.shortage), 0)

    def test_claimed_before_the_gate(self):
        """The truck's mismatch claimed and settled before the gate is validated: the loss follows"""
        order = self._import()
        self._bill(order)
        gate = self._gate(order.picking_ids)
        gate.sg_gate_truck_ids.line_ids.actual_qty = 9900
        gate.sg_gate_truck_ids.action_check()
        refund = self._settle(self._claim(gate), 60)
        self.assertEntry(refund, [(self.payable, 7320, 0), (self.shortage, 0, 7320)])
        self._receive(gate, 9900)
        self.assertEntry(self._scraps(gate).account_move_id, [(self.shortage, 14640, 0), (self.stock_account, 0, 14640)])
        self.assertEqual(self._balance(self.shortage), 7320)

    def test_claim_by_hand(self):
        """Create Claim on the order, no transfer on it: the order's missing goods, unless another
        claim is about them"""
        gate = self._short()
        order = gate._claim_purchase_order()
        claim = self.env['purchase.supplier.claim'].browse(order.action_create_claim()['res_id'])
        with Form(claim) as form:
            form.claim_type = 'shortage'
            with form.line_ids.new() as line:
                line.product_id = self.reel
                line.qty_expected, line.qty_received, line.qty_claimed = 10000, 9900, 100
        self.assertEqual(claim._sg_loss_moves(), self._scraps(gate))
        other = self._claim(gate)
        self.assertFalse(claim._sg_loss_moves())
        self.assertEqual(other._sg_loss_moves(), self._scraps(gate))
        other.action_cancel()
        claim.action_submit()
        self.assertEntry(self._settle(claim, 60), [(self.payable, 7320, 0), (self.shortage, 0, 7320)])

    def test_other_claims_unchanged(self):
        """Damage, quality and a shortage outside the import steps: the goods' expense account"""
        gate = self._short()
        order = gate._claim_purchase_order()
        for claim_type in ('damage', 'quality'):
            claim = self.env['purchase.supplier.claim']._create_claim(
                order, claim_type, [{'product': self.reel, 'qty_claimed': 50}])
            claim.action_submit()
            refund = self._settle(claim, 60)
            self.assertEntry(refund, [(self.payable, 7320, 0), (self.clearing, 0, 7320)])
            self.assertFalse(refund.invoice_line_ids.product_id)
        local = self.env['purchase.order'].create({
            'partner_id': self.vendor.id, 'currency_id': self.usd.id,
            'picking_type_id': self.env.ref('stock.warehouse0').in_type_id.id,
            'order_line': [(0, 0, {'product_id': self.reel.id, 'product_qty': 10, 'price_unit': 1200})]})
        local.picking_type_id = self.env.ref('stock.warehouse0').in_type_id
        claim = self.env['purchase.supplier.claim']._create_claim(
            local, 'shortage', [{'product': self.reel, 'qty_expected': 10000, 'qty_received': 9900}])
        claim.state = 'submitted'
        self.assertEntry(self._settle(claim, 60), [(self.payable, 7320, 0), (self.clearing, 0, 7320)])

    def test_valued_at_the_closing(self):
        """Goods valued at the closing have no entry at the gate: still the account of the location"""
        self.reel.categ_id = self.reel.categ_id.copy({'name': 'Reels, periodic', 'property_valuation': 'periodic'})
        gate = self._short()
        self.assertFalse(self._scraps(gate).account_move_id)
        self.assertEntry(self._settle(self._claim(gate), 60), [(self.payable, 7320, 0), (self.shortage, 0, 7320)])
