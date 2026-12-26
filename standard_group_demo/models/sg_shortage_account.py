from odoo import fields, models

LOCATION = 'standard_group_demo.pkg_location_import_missing'
CLAIM_PRODUCT = 'standard_group_demo.pkg_product_shortage_claim'


class ResCompany(models.Model):
    """One account for the goods missing on an import and the money recovered for them: the Loss
    Account of Import / Missing Goods and the expense account of the Import Shortage Claim product"""
    _inherit = 'res.company'

    sg_shortage_account_id = fields.Many2one(
        'account.account', string='Import Shortage and Claims Account', check_company=True,
        compute='_compute_sg_shortage_account_id', inverse='_inverse_sg_shortage_account_id',
        domain=[('account_type', 'not in', ('asset_receivable', 'liability_payable', 'asset_cash', 'liability_credit_card'))],
        help="Debited with the value of the goods missing on an import, credited with the supplier's credit note "
             "for them. Sets the Loss Account of the Missing Goods location and the expense account of the Import "
             "Shortage Claim product. Entries already booked stay on the account they have.")

    def _sg_shortage_location(self):
        """Import / Missing Goods, when it is this company's"""
        self.ensure_one()
        location = self.env.ref(LOCATION, raise_if_not_found=False)
        return location if location and location.company_id == self else self.env['stock.location']

    def _sg_shortage_product(self):
        product = self.env.ref(CLAIM_PRODUCT, raise_if_not_found=False)
        return (product or self.env['product.template']).with_company(self)

    def _compute_sg_shortage_account_id(self):
        for company in self:
            company.sg_shortage_account_id = company.sudo()._sg_shortage_location().valuation_account_id

    def _inverse_sg_shortage_account_id(self):
        for company in self.sudo():
            account = company.sg_shortage_account_id
            if location := company._sg_shortage_location():
                location.valuation_account_id = account
                company._sg_shortage_product().property_account_expense_id = account

    def _sg_setup_shortage_account(self):
        """Once (install, or migration 20.0.2.90.0): the account "Import Shortage and Claims" on the
        location and the product, each only when it has none. The accountant's choice afterwards: no
        update writes it again"""
        for company in self.sudo():
            location, product = company._sg_shortage_location(), company._sg_shortage_product()
            if not location or not product:
                continue
            account = location.valuation_account_id or product.property_account_expense_id \
                or company._sg_make_shortage_account()
            if not location.valuation_account_id:
                location.valuation_account_id = account
            if not product.property_account_expense_id:
                product.property_account_expense_id = account

    def _sg_make_shortage_account(self):
        """Beside Write Off Inventory (820040, Other Expenses), where the loss was booked before"""
        self.ensure_one()
        Account = self.env['account.account'].with_company(self).with_context(active_test=False)
        name = "Import Shortage and Claims"
        account = Account.search([('name', '=', name), ('company_ids', 'in', self.ids), ('active', '=', True)], limit=1)
        if account:
            return account
        code = '820080'
        if Account.search_count([('code', '=', code), ('company_ids', 'in', self.ids)]):
            code = Account._search_new_account_code(code)
        return Account.create({
            'name': name, 'code': code, 'account_type': 'expense_other', 'company_ids': [(6, 0, self.ids)],
            'tag_ids': [(6, 0, self.account_stock_valuation_id.account_stock_variation_id.tag_ids.ids)],
        })


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    sg_shortage_account_id = fields.Many2one(related='company_id.sg_shortage_account_id', readonly=False)


class PurchaseSupplierClaim(models.Model):
    _inherit = 'purchase.supplier.claim'

    def _sg_shortage_pickings(self):
        """The transfers whose missing goods the claim is about: its own and its backorders, else (a
        claim by hand) those of the order that no other claim is about"""
        self.ensure_one()
        Picking = self.env['stock.picking'].sudo()

        def with_backorders(pickings):
            found = pickings
            while pickings := Picking.search([('backorder_id', 'in', pickings.ids)]) - found:
                found |= pickings
            return found

        others = self.sudo().purchase_id.claim_ids.filtered(
            lambda c: c != self and c.claim_type == 'shortage' and c.state != 'cancelled').picking_id - self.sudo().picking_id
        if self.picking_id:
            return with_backorders(self.sudo().picking_id) - others
        moves = step = self.sudo().purchase_id.order_line.move_ids
        while step := step.move_dest_ids - moves:
            moves |= step
        return with_backorders(moves.picking_id) - with_backorders(others)

    def _sg_loss_moves(self):
        """The scraps of the claim's missing goods to Import / Missing Goods (sg_import_missing.py)"""
        self.ensure_one()
        location = self.company_id._sg_shortage_location()
        Move = self.env['stock.move'].sudo()
        if self.claim_type != 'shortage' or not location or not self.purchase_id:
            return Move
        return Move.search([
            ('picking_id', 'in', self._sg_shortage_pickings().ids), ('location_dest_id', '=', location.id),
            ('state', '=', 'done'), ('product_id', 'in', self.line_ids.product_id.ids)], order='id')

    def _sg_shortage_credit_account(self, line):
        """The account that holds the loss of the line's goods, for their credit note. None when the
        loss is not on it: a shortage outside the import steps, or recorded before this account"""
        self.ensure_one()
        company = self.company_id.sudo()
        location, product = company._sg_shortage_location(), company._sg_shortage_product()
        none = self.env['account.account']
        if self.claim_type != 'shortage' or not location or not product:
            return none
        account = product.property_account_expense_id or product._get_product_accounts()['expense']
        moves = self._sg_loss_moves().filtered(lambda m: m.product_id == line.product_id)
        if not moves:
            # the gate's truck mismatch is claimed before the gate is validated: the loss will come
            picking = self.sudo().picking_id
            coming = picking.state not in ('done', 'cancel') and picking.picking_type_id in picking._sg_missing_goods_types()
            return account if coming and location.valuation_account_id else none
        entry_lines = moves.account_move_id.line_ids.filtered(lambda l: l.stock_move_id in moves and l.parent_state == 'posted')
        if not entry_lines:
            # valued at the closing only: the closing books the loss on the location's account
            return account if location.valuation_account_id and line.product_id.sudo().with_company(company).valuation == 'periodic' else none
        booked = max(entry_lines.account_id, key=lambda a: sum(entry_lines.filtered(lambda l: l.account_id == a).mapped('balance')))
        # the account changed since the loss: the credit note follows the loss. Two accounts chosen on
        # purpose, one for the loss and one for the recovery: the product's
        return booked if location.valuation_account_id == account else account

    def _credit_note_line_vals(self, line):
        vals = super()._credit_note_line_vals(line)
        if account := self._sg_shortage_credit_account(line):
            vals.update(product_id=self.company_id._sg_shortage_product().product_variant_id.id, account_id=account.id)
        return vals
