import hashlib
import json

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date


class SaleOrder(models.Model):
    """The Proforma Invoice (PI) of the order: for a deemed export against a local back-to-back LC"""
    _inherit = 'sale.order'

    pi_number = fields.Char(string="PI Number", readonly=True, copy=False, index='btree_not_null',
                            help="Given by the \"Generate PI\" button (sequence PI/year/number).")
    pi_date = fields.Date(string="PI Date", copy=False)
    end_buyer_id = fields.Many2one('res.partner', string="End Buyer",
                                   help="The foreign buyer of the garments (the export LC's applicant).")
    export_lc_number = fields.Char(string="Export LC / Contract No")
    export_lc_date = fields.Date(string="Export LC / Contract Date")
    buyer_order_ref = fields.Char(string="Style / Order Ref")
    ud_number = fields.Char(string="UD No", help="Utilization Declaration (BGMEA / BKMEA)")
    ud_date = fields.Date(string="UD Date")

    partner_commercial_id = fields.Many2one(related='partner_id.commercial_partner_id', string="Customer Entity")
    company_partner_id = fields.Many2one(related='company_id.partner_id', string="Company Partner")
    lc_opening_bank_id = fields.Many2one(
        'res.partner.bank', string="LC Opening Bank",
        compute='_compute_lc_opening_bank_id', store=True, readonly=False, precompute=True,
        domain="[('partner_id', '=', partner_commercial_id)]",
        help="The applicant's (customer's) bank account at the bank opening the LC.")
    lc_advising_bank_id = fields.Many2one(
        'res.partner.bank', string="Advising Bank",
        compute='_compute_lc_advising_bank_id', store=True, readonly=False, precompute=True,
        domain="[('partner_id', '=', company_partner_id)]",
        help="The beneficiary's (company's) bank account, where the LC is to be advised.")
    lc_open_days = fields.Integer(string="LC Opening Deadline (days)",
                                  help="The LC is to be opened within these days from the PI date.")
    delivery_lead_days = fields.Integer(string="Delivery Lead Time (days)",
                                        help="Delivery within these days of receiving the LC.")
    lc_expiry_date = fields.Date(string="LC Expiry Date")
    lc_tolerance = fields.Float(string="Quantity / Value Tolerance (%)", digits=(16, 2))
    partial_delivery = fields.Boolean(string="Partial Delivery Allowed", default=True)
    lc_document_ids = fields.Many2many(
        'lc.required.document', 'sale_order_lc_document_rel', 'order_id', 'document_id',
        string="Required Documents",
        compute='_compute_lc_document_ids', store=True, readonly=False, precompute=True)
    country_of_origin_id = fields.Many2one(
        'res.country', string="Country of Origin",
        default=lambda self: self.env.ref('base.bd', raise_if_not_found=False))
    pi_version_ids = fields.One2many('sale.order.pi.version', 'order_id', string="PI Versions", copy=False)
    pi_version_count = fields.Integer(compute='_compute_pi_version_count')
    master_pi_id = fields.Many2one('sale.master.pi', string="Master PI", readonly=True, copy=False,
                                   index='btree_not_null', ondelete='set null',
                                   help="The Proforma Invoice of several orders this order is merged into")
    # the back-to-back LC the customer opened (against the PI or the Master PI)
    btb_lc_number = fields.Char(string="Back-to-Back LC No", copy=False, tracking=True, index='btree_not_null')
    btb_lc_date = fields.Date(string="LC Date", copy=False)
    btb_lc_amount = fields.Monetary(string="LC Value", copy=False,
                                    help="The value of the whole LC (it can cover several orders)")

    @api.depends('partner_id')
    def _compute_lc_opening_bank_id(self):
        for order in self:
            order.lc_opening_bank_id = order.partner_id.commercial_partner_id.lc_opening_bank_id

    @api.depends('company_id')
    def _compute_lc_advising_bank_id(self):
        for order in self:
            order.lc_advising_bank_id = order.company_id.lc_advising_bank_id

    @api.depends('partner_id')
    def _compute_lc_document_ids(self):
        for order in self:
            order.lc_document_ids = order.partner_id.commercial_partner_id.lc_document_ids

    @api.depends('pi_version_ids')
    def _compute_pi_version_count(self):
        for order in self:
            order.pi_version_count = len(order.pi_version_ids)

    def action_generate_pi(self):
        """Give the orders their PI number (and date) and issue their PI, then download it. Issued
        already: a new version (v2, v3...) only when the PI changed since the latest one, else the
        latest one printed again."""
        if any(order.state == 'cancel' for order in self):
            raise UserError(self.env._("A cancelled order has no Proforma Invoice."))
        for order in self.filtered(lambda o: not o.pi_number):
            pi_date = order.pi_date or fields.Date.context_today(order)
            order.write({
                'pi_date': pi_date,
                'pi_number': self.env['ir.sequence'].with_company(order.company_id).next_by_code(
                    'sale.order.proforma.bd', sequence_date=pi_date),
            })
        for order in self:
            if order._pi_changed():
                order._issue_pi_version()
        return self._pi_download_action()

    def action_new_pi_version(self, note=False):
        """The order changed after its PI was issued: issue the next version (v2, v3...). Nothing
        on the PI changed: the latest version, printed again."""
        self.ensure_one()
        if self.state == 'cancel':
            raise UserError(self.env._("A cancelled order has no Proforma Invoice."))
        if not self.pi_number:
            return self.action_generate_pi()
        if self._pi_changed():
            self._issue_pi_version(note=note)
        return self._pi_download_action()

    def _pi_fingerprint(self):
        """A hash of what the PI shows: header, lines, terms, amounts, banks, buyer, date"""
        self.ensure_one()
        lines = [(
            line.display_type or '', line.name or '', line.product_id.id, line.hs_code or '',
            line.product_uom_id.id, line.product_uom_qty, line.price_reduce_taxexcl, line.price_subtotal,
        ) for group in self._get_pi_line_groups() for line in group[1]]
        data = {
            'header': self._get_pi_header(),
            'lines': lines,
            'terms': self._get_pi_terms(),
            'amounts': [self.amount_untaxed, self.amount_tax, self.amount_total],
            'currency': self.currency_id.id,
            'partner': [self.partner_id.id, self.partner_id.commercial_partner_id.id],
            'banks': [self.lc_advising_bank_id.id, self.lc_opening_bank_id.id],
            'pi': [self.pi_number, str(self.pi_date)],
            'note': str(self.note or ''),
        }
        return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()

    def _pi_changed(self):
        """No PI issued yet, or the PI now differs from its latest version"""
        self.ensure_one()
        latest = self._latest_pi_version()
        return not latest or latest.content_hash != self._pi_fingerprint()

    def _issue_pi_version(self, note=False):
        """Print the PI as it is now, with the next version number, and keep its PDF"""
        self.ensure_one()
        version = max(self.pi_version_ids.mapped('version') or [0]) + 1
        pdf = self.env['ir.actions.report'].with_context(pi_version=version)._render_qweb_pdf(
            'bd_proforma_invoice.action_report_proforma_invoice_bd', self.ids)[0]
        record = self.env['sale.order.pi.version'].create({
            'order_id': self.id,
            'pi_number': self.pi_number,
            'version': version,
            'pi_date': self.pi_date,
            'currency_id': self.currency_id.id,
            'amount_total': self.amount_total,
            'note': note,
            'content_hash': self._pi_fingerprint(),
        })
        record.attachment_id = self.env['ir.attachment'].create({
            'name': 'Proforma Invoice %s v%s.pdf' % (self.pi_number.replace('/', '-'), version),
            'raw': pdf,
            'mimetype': 'application/pdf',
            'res_model': record._name,
            'res_id': record.id,
        })
        self.message_post(body=self.env._("Proforma Invoice %(pi)s issued (%(amount)s).", pi=record.display_name,
                                          amount=self.currency_id.format(self.amount_total)))
        return record

    def _latest_pi_version(self):
        self.ensure_one()
        return self.pi_version_ids.sorted('version', reverse=True)[:1]

    def _pi_download_action(self):
        if len(self) == 1:
            return self._latest_pi_version().action_download()
        return self.env.ref('bd_proforma_invoice.action_report_proforma_invoice_bd').report_action(self)

    def action_view_pi_versions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("PI Versions"),
            'res_model': 'sale.order.pi.version',
            'view_mode': 'list,form',
            'domain': [('order_id', '=', self.id)],
            'context': {'default_order_id': self.id},
        }

    def action_send_pi(self):
        """Choose the PI version to email"""
        self.ensure_one()
        if not self.pi_version_ids:
            raise UserError(self.env._("Generate the PI first."))
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Send Proforma Invoice"),
            'res_model': 'sale.pi.send.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_order_id': self.id},
        }

    # ---- Master PI and back-to-back LC (several orders) ------------------------------------

    def _check_same_customer(self, what):
        if len(self.partner_id.commercial_partner_id) > 1:
            raise UserError(self.env._("%s: select the orders of one customer only.", what))
        if len(self.currency_id) > 1:
            raise UserError(self.env._("%s: select orders in one currency only.", what))
        if len(self.company_id) > 1:
            raise UserError(self.env._("%s: select the orders of one company only.", what))
        if cancelled := self.filtered(lambda o: o.state == 'cancel'):
            raise UserError(self.env._("%(what)s: %(orders)s cancelled.", what=what,
                                       orders=', '.join(cancelled.mapped('name'))))

    def action_create_master_pi(self):
        """One Proforma Invoice for the selected orders (one customer, one currency)"""
        if not self:
            raise UserError(self.env._("Select the sales orders to merge."))
        self._check_same_customer(self.env._("Master PI"))
        if len(self.partner_shipping_id) > 1:
            raise UserError(self.env._(
                "Master PI: the orders deliver to different addresses (%s). Merge only the orders with one "
                "delivery address.", ', '.join(self.partner_shipping_id.mapped('display_name'))))
        if merged := self.filtered('master_pi_id'):
            raise UserError(self.env._(
                "Already in a Master PI: %s. Remove them from the selection.",
                ', '.join('%s (%s)' % (o.name, o.master_pi_id.pi_number) for o in merged)))
        pi = self.env['sale.master.pi'].create({
            'company_id': self.company_id.id,
            'partner_id': self.partner_id.commercial_partner_id.id,
            'currency_id': self.currency_id.id,
        })
        self.master_pi_id = pi
        pi.message_post(body=self.env._("Created from %s.", ', '.join(self.mapped('name'))))
        for order in self:
            order.message_post(body=self.env._("Merged into Master PI %s.", pi.pi_number))
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'sale.master.pi',
            'res_id': pi.id,
            'view_mode': 'form',
        }

    def action_view_master_pi(self):
        """The Master PI of the order (its smart button)"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Master PI"),
            'res_model': 'sale.master.pi',
            'res_id': self.master_pi_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
        }

    def _check_btb_lc_orders(self):
        self._check_same_customer(self.env._("Back-to-back LC"))

    def action_record_btb_lc(self):
        if not self:
            raise UserError(self.env._("Select the sales orders of the LC."))
        self._check_btb_lc_orders()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Record Back-to-Back LC"),
            'res_model': 'sale.btb.lc.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'active_model': 'sale.order', 'active_ids': self.ids},
        }

    # ---- the PI report --------------------------------------------------------------------

    def _get_pi_header(self):
        self.ensure_one()
        return {
            'our_ref': self.name,
            'your_ref': self.client_order_ref,
            'end_buyer': self.end_buyer_id.display_name,
            'style': self.buyer_order_ref,
        }

    def _get_pi_line_groups(self):
        self.ensure_one()
        return [(False, self.order_line)]

    def _get_pi_terms(self, orders=None):
        """The terms and conditions of the Proforma Invoice, from the fields that are filled:
        a list of (text, sub-items). `orders`: a Master PI's orders, for their export LCs and UDs."""
        self.ensure_one()
        orders = orders or self

        def date(value):
            return format_date(self.env, value)

        def ref(number, on_date):
            return self.env._("%(number)s dated %(date)s", number=number, date=date(on_date)) if on_date else number

        terms = []
        payment = self.payment_term_id._get_lc_payment_text() if self.payment_term_id else ''
        if payment:
            terms.append(payment)
        elif self.payment_term_id:
            terms.append(self.env._("Payment: %s.", self.payment_term_id.name))
        if self.lc_open_days:
            terms.append(self.env._("The LC is to be opened within %s days from the PI date.", self.lc_open_days))
        if self.lc_opening_bank_id.bank_name:
            terms.append(self.env._("The LC is to be opened through %s.", ', '.join(filter(None, [
                self.lc_opening_bank_id.bank_name, self.lc_opening_bank_id.branch_name]))))
        if self.delivery_lead_days:
            terms.append(self.env._("Delivery within %s days of receipt of the LC.", self.delivery_lead_days))
        if delivery_date := self.commitment_date or self.expected_date:
            terms.append(self.env._("Delivery date: %s.", date(delivery_date.date())))
        shipping = self.partner_shipping_id
        if shipping:
            place = ', '.join(filter(None, [
                shipping.name if shipping != self.partner_id.commercial_partner_id else False,
                shipping.street, shipping.street2, shipping.city, shipping.zip, shipping.country_id.name]))
            if place:
                terms.append(self.env._("Place of delivery: %s.", place))
        terms.append(self.env._("Partial delivery allowed.") if self.partial_delivery
                     else self.env._("Partial delivery not allowed."))
        if self.lc_tolerance:
            terms.append(self.env._("Tolerance: %s%% more or less in quantity and value is acceptable.",
                                    ('%.2f' % self.lc_tolerance).rstrip('0').rstrip('.')))
        if self.lc_expiry_date:
            terms.append(self.env._("LC expiry date: %s.", date(self.lc_expiry_date)))
        if self.country_of_origin_id:
            terms.append(self.env._("Country of origin: %s.", self.country_of_origin_id.name))
        export_lcs = list(dict.fromkeys(ref(o.export_lc_number, o.export_lc_date) for o in orders if o.export_lc_number))
        if export_lcs:
            terms.append(self.env._("Export LC / Contract No: %s.", '; '.join(export_lcs)))
        uds = list(dict.fromkeys(ref(o.ud_number, o.ud_date) for o in orders if o.ud_number))
        if uds:
            terms.append(self.env._("UD No: %s.", '; '.join(uds)))
        terms = [(text, []) for text in terms]
        if self.lc_document_ids:
            terms.append((self.env._("Documents required for negotiation:"), self.lc_document_ids.mapped('name')))
        terms.append((self.env._("The LC must mention the beneficiary's BIN and the HS code of the goods."), []))
        return terms
