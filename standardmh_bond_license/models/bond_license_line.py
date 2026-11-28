from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class BondLicenseLine(models.Model):
    _name = 'bond.license.line'
    _description = 'Bond License Item'
    _order = 'license_id, sequence, id'

    license_id = fields.Many2one('bond.license', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='license_id.company_id', store=True, index=True)
    license_state = fields.Selection(related='license_id.state', string='License Status')
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Item', required=True, help="The item as written on the license")
    hs_code = fields.Char(string='HS Code')
    product_ids = fields.Many2many(
        'product.product', string='Products',
        help="The products that count against this item: their receipts are deducted from it")
    uom_id = fields.Many2one('uom.uom', string='License Unit', required=True,
                             default=lambda self: self.env.ref('uom.product_uom_kgm', raise_if_not_found=False))
    permitted_qty = fields.Float(string='Permitted', digits='Product Unit', required=True)
    deduction_ids = fields.One2many('bond.license.deduction', 'line_id', string='Deductions')
    used_qty = fields.Float(string='Used', digits='Product Unit', compute='_compute_balance', store=True)
    remaining_qty = fields.Float(string='Remaining', digits='Product Unit', compute='_compute_balance', store=True)
    remaining_pct = fields.Float(string='Remaining (%)', compute='_compute_balance', store=True, aggregator=False)
    used_pct = fields.Float(string='Used (%)', compute='_compute_balance', store=True, aggregator=False)
    committed_qty = fields.Float(
        string='Committed', digits='Product Unit', compute='_compute_committed_qty',
        help="Ordered on confirmed purchase orders of the license's period, not deducted yet")
    low_balance_pct = fields.Float(string='Low Balance (%)', default=10.0, aggregator=False)
    low_balance_notified = fields.Boolean(copy=False)

    @api.depends('permitted_qty', 'deduction_ids.qty')
    def _compute_balance(self):
        for line in self:
            used = sum(line.deduction_ids.mapped('qty'))
            line.used_qty = used
            line.remaining_qty = line.permitted_qty - used
            line.used_pct = 100.0 * used / line.permitted_qty if line.permitted_qty else 0.0
            line.remaining_pct = 100.0 - line.used_pct if line.permitted_qty else 0.0

    def _committed_purchase_lines(self):
        """Lines of confirmed POs under bond, confirmed in the license period, with a product of
        these items and something left to deduct"""
        if not self:
            return self.env['purchase.order.line']
        domain = [
            ('order_id.state', '=', 'purchase'),
            ('product_id', 'in', self.product_ids.ids),
            ('company_id', 'in', self.company_id.ids),
        ]
        lines = self.env['purchase.order.line'].sudo().search(domain)
        return lines.filtered(lambda l: l.order_id._bond_applies() and any(
            item._covers(l.product_id, fields.Date.to_date(l.order_id.date_approve or l.order_id.date_order))
            for item in self) and l._bond_to_deduct() > 0)

    def _covers(self, product, date):
        self.ensure_one()
        return product in self.product_ids and self.license_id.date_start <= date <= self.license_id.date_end

    def _compute_committed_qty(self):
        po_lines = self._committed_purchase_lines()
        for line in self:
            total = 0.0
            for po_line in po_lines:
                date = fields.Date.to_date(po_line.order_id.date_approve or po_line.order_id.date_order)
                if po_line.company_id == line.company_id and line._covers(po_line.product_id, date):
                    total += line._to_license_uom(po_line._bond_to_deduct(), po_line.product_id.uom_id,
                                                  raise_if_failure=False)
            line.committed_qty = total

    @api.constrains('product_ids', 'uom_id')
    def _check_units(self):
        for line in self:
            for product in line.product_ids:
                if not product.uom_id._has_common_reference(line.uom_id):
                    raise ValidationError(self.env._(
                        "%(product)s is counted in %(product_uom)s, which cannot be converted to the "
                        "license unit %(uom)s of %(item)s.", product=product.display_name,
                        product_uom=product.uom_id.name, uom=line.uom_id.name, item=line.name))

    def _to_license_uom(self, qty, from_uom, raise_if_failure=True):
        """A quantity in another unit, in the license's unit"""
        self.ensure_one()
        if from_uom == self.uom_id:
            return qty
        if not from_uom._has_common_reference(self.uom_id):
            if raise_if_failure:
                raise UserError(self.env._(
                    "Bond license %(license)s counts %(item)s in %(uom)s: %(from_uom)s cannot be "
                    "converted to it. Fix the product's unit or the license unit.",
                    license=self.license_id.name, item=self.name, uom=self.uom_id.name, from_uom=from_uom.name))
            return 0.0
        return from_uom._compute_quantity(qty, self.uom_id, round=False)

    @api.model
    def _find_for_product(self, product, date, company):
        """The license item to deduct a product from on a date: active licenses valid on that
        date; when several, the license that ends first. Returns (item, overlapping items)"""
        lines = self.sudo().search([
            ('product_ids', 'in', product.id),
            ('company_id', '=', company.id),
            ('license_id.state', '=', 'active'),
            ('license_id.date_start', '<=', date),
            ('license_id.date_end', '>=', date),
        ]).sorted(lambda l: (l.license_id.date_end, l.license_id.id, l.sequence, l.id))
        return lines[:1], lines[1:]

    @api.model
    def _is_licensed(self, product, company):
        """Whether a product is on any license of the company (any state)"""
        return bool(self.sudo().search_count(
            [('product_ids', 'in', product.id), ('company_id', '=', company.id)], limit=1))

    def _check_low_balance(self):
        """An activity when the balance drops under the item's low balance %, once (again after
        the balance went back up)"""
        for line in self.sudo():
            low = line.permitted_qty and line.remaining_pct < line.low_balance_pct
            if low and not line.low_balance_notified:
                line.license_id._bond_activity(
                    self.env._("Bond license balance low"),
                    self.env._("%(item)s of bond license %(license)s: %(remaining)s %(uom)s left "
                               "(%(pct).1f %% of %(permitted)s).", item=line.name, license=line.license_id.name,
                               remaining=round(line.remaining_qty, 2), uom=line.uom_id.name,
                               pct=line.remaining_pct, permitted=line.permitted_qty))
                line.low_balance_notified = True
            elif not low and line.low_balance_notified:
                line.low_balance_notified = False

    def _balance_label(self):
        self.ensure_one()
        return self.env._("%(license)s · %(item)s: %(remaining)s %(uom)s left", license=self.license_id.name,
                          item=self.name, remaining='{:,.2f}'.format(self.remaining_qty), uom=self.uom_id.name)
