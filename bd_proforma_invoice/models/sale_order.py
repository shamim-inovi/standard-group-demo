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

    def action_generate_pi(self):
        """Give the orders their PI number (and date), then print the Proforma Invoice"""
        if any(order.state == 'cancel' for order in self):
            raise UserError(self.env._("A cancelled order has no Proforma Invoice."))
        for order in self.filtered(lambda o: not o.pi_number):
            pi_date = order.pi_date or fields.Date.context_today(order)
            order.write({
                'pi_date': pi_date,
                'pi_number': self.env['ir.sequence'].with_company(order.company_id).next_by_code(
                    'sale.order.proforma.bd', sequence_date=pi_date),
            })
        return self.env.ref('bd_proforma_invoice.action_report_proforma_invoice_bd').report_action(self)

    def _get_pi_terms(self):
        """The terms and conditions of the Proforma Invoice, from the fields that are filled:
        a list of (text, sub-items)"""
        self.ensure_one()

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
        terms.append(self.env._("Partial delivery allowed.") if self.partial_delivery
                     else self.env._("Partial delivery not allowed."))
        if self.lc_tolerance:
            terms.append(self.env._("Tolerance: %s%% more or less in quantity and value is acceptable.",
                                    ('%.2f' % self.lc_tolerance).rstrip('0').rstrip('.')))
        if self.lc_expiry_date:
            terms.append(self.env._("LC expiry date: %s.", date(self.lc_expiry_date)))
        if self.country_of_origin_id:
            terms.append(self.env._("Country of origin: %s.", self.country_of_origin_id.name))
        if self.export_lc_number:
            terms.append(self.env._("Export LC / Contract No: %s.", ref(self.export_lc_number, self.export_lc_date)))
        if self.ud_number:
            terms.append(self.env._("UD No: %s.", ref(self.ud_number, self.ud_date)))
        terms = [(text, []) for text in terms]
        if self.lc_document_ids:
            terms.append((self.env._("Documents required for negotiation:"), self.lc_document_ids.mapped('name')))
        terms.append((self.env._("The LC must mention the beneficiary's BIN and the HS code of the goods."), []))
        return terms
