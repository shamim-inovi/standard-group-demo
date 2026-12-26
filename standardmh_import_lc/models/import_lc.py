import base64
import logging
from datetime import timedelta

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tools.binary import BinaryValue

from odoo.addons.VendorBid.utils.mail_utils import get_smtp_server_email

_logger = logging.getLogger(__name__)

LC_STATES = [
    ('draft', 'Draft'),
    ('to_approve', 'To Approve'),
    ('approved', 'Approved'),
    ('submitted', 'Submitted to Bank'),
    ('opened', 'Opened'),
    ('docs_received', 'Documents Received'),
    ('accepted', 'Accepted'),
    ('paid', 'Paid'),
    ('cancelled', 'Cancelled'),
]


class PurchaseImportLc(models.Model):
    """The import LC opened for a PO (one per PO, a cancelled one aside), from the supplier's
    accepted Proforma Invoice up to the payment at maturity"""
    _name = 'purchase.import.lc'
    _description = 'Import LC'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'procurement.approval.mixin']
    _order = 'id desc'

    _approval_scope = 'lc'
    _approval_activity_xmlid = 'standardmh_import_lc.mail_activity_type_lc_approval'

    name = fields.Char(string='Reference', required=True, readonly=True, copy=False, default='/')
    order_id = fields.Many2one('purchase.order', string='Purchase Order', required=True, index=True,
                               ondelete='restrict', tracking=True, domain="[('state', '=', 'purchase')]")
    partner_id = fields.Many2one(related='order_id.partner_id', string='Vendor', store=True, index=True)
    user_id = fields.Many2one(related='order_id.user_id', string='Buyer', store=True)
    company_id = fields.Many2one(related='order_id.company_id', store=True)
    supplier_pi_id = fields.Many2one('purchase.supplier.pi', string='Supplier PI', readonly=True,
                                     domain="[('order_id', '=', order_id), ('state', '=', 'accepted')]")
    bank_id = fields.Many2one(
        'res.partner.bank', string='Issuing Bank', tracking=True,
        domain="[('partner_id', '=', company_partner_id)]",
        help="The company's bank that opens the LC (a bank account of the company)")
    company_partner_id = fields.Many2one(related='company_id.partner_id')
    lc_type = fields.Selection([('sight', 'LC at sight'), ('usance', 'Usance LC (deferred)')], string='LC Type',
                               required=True, default='sight', tracking=True)
    tenor_days = fields.Integer(string='Tenor (days)', tracking=True)
    amount = fields.Monetary(required=True, tracking=True)
    currency_id = fields.Many2one('res.currency', required=True)
    expiry_date = fields.Date(
        string='Expiry Date', tracking=True,
        help="Proposed 21 days after the latest shipment date (the period to present the documents); can be changed")
    latest_shipment_date = fields.Date(
        string='Latest Shipment Date', tracking=True,
        help="The supplier must ship by this date (the LC's latest date of shipment, field 44C of the SWIFT "
             "message)")
    actual_shipment_date = fields.Date(
        string='Actual Shipment Date', tracking=True, copy=False,
        help="The day the goods were shipped: filled when the supplier uploads the Bill of Lading on the "
             "portal, or when the Shipment on Board transfer is validated; else entered (or corrected) by a "
             "Procurement Officer or Manager")
    lc_number = fields.Char(string='LC Number', tracking=True, copy=False, help="The LC number given by the bank")
    issue_date = fields.Date(string='Issue Date', tracking=True, copy=False)
    bank_submission_date = fields.Date(string='Bank Submission Date', tracking=True, copy=False)
    docs_received_date = fields.Date(string='Documents Received', tracking=True, copy=False)
    discrepancy_note = fields.Text(string='Discrepancies', copy=False)
    acceptance_date = fields.Date(string='Acceptance Date', tracking=True, copy=False)
    maturity_date = fields.Date(
        string='Maturity Date', compute='_compute_maturity_date', store=True, readonly=False, tracking=True,
        copy=False, help="When the bank pays: the acceptance date (at sight), or the acceptance plus the tenor (usance)")
    payment_date = fields.Date(string='Payment Date', tracking=True, copy=False)
    bill_count = fields.Integer(compute='_compute_bill_count')
    notes = fields.Html(string='Notes')
    cancel_reason = fields.Text(string='Cancellation Reason', readonly=True, copy=False)
    state = fields.Selection(LC_STATES, default='draft', required=True, readonly=True, tracking=True, index=True,
                             copy=False, group_expand=True)
    approval_ids = fields.One2many('procurement.approval.line', 'lc_id', string='Approvals', readonly=True)
    document_ids = fields.One2many('purchase.import.lc.document', 'lc_id', string='Documents')
    document_count = fields.Integer(compute='_compute_document_count')
    lc_copy_ids = fields.Many2many('purchase.import.lc.document', compute='_compute_document_count',
                                   string='LC Copy')
    # the margin the bank takes when it opens the LC (paid to the bank, not the supplier)
    margin_percent = fields.Float(
        string='LC Margin (%)', digits=(5, 2), tracking=True,
        default=lambda self: self.env.company.lc_margin_percent,
        help="The part of the LC value the bank takes from the company when it opens the LC")
    margin_amount = fields.Monetary(string='Margin Amount', compute='_compute_margin_amount', store=True)
    payment_journal_id = fields.Many2one(
        'account.journal', string='Payment Journal', compute='_compute_payment_journal_id', store=True,
        readonly=False, check_company=True, domain="[('type', '=', 'bank')]",
        help="The bank journal of the LC's payments (the margin, the payment at sight or at maturity): the "
             "journal of the issuing bank's account, else the first bank journal")
    payment_ids = fields.One2many('account.payment', 'import_lc_id', string='LC Payments', readonly=True)
    payment_count = fields.Integer(compute='_compute_paid')
    payments_unmatched = fields.Boolean(compute='_compute_payments_unmatched')
    paid_amount = fields.Monetary(string='Paid', compute='_compute_paid',
                                  help="The LC's payments (margin included) and the payments of the PO's vendor bills")
    paid_percent = fields.Float(string='Paid (%)', compute='_compute_paid')
    remaining_amount = fields.Monetary(string='Remaining', compute='_compute_paid')
    # the badge at the top right of the form: the stage and where it stands within it
    status_badge = fields.Char(string='Where It Stands', compute='_compute_status_badge')
    status_badge_tone = fields.Selection(
        [('muted', 'Muted'), ('info', 'Info'), ('warning', 'Warning'), ('success', 'Success'),
         ('danger', 'Danger')], compute='_compute_status_badge')

    _one_lc_per_order = models.UniqueIndex(
        "(order_id) WHERE state != 'cancelled'",
        "A purchase order has one import LC (a cancelled one aside).")

    # ---- creation -------------------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        Order = self.env['purchase.order']
        self.flush_model(['state'])  # an LC just cancelled frees its order (the unique index)
        for vals in vals_list:
            order = Order.browse(vals.get('order_id')).sudo()
            if self.sudo().search_count([('order_id', '=', order.id), ('state', '!=', 'cancelled')]):
                raise UserError(self.env._("%s already has an import LC.", order.name))
            pi = order.supplier_pi_ids.filtered(lambda p: p.state == 'accepted')[:1]
            if not pi:
                raise UserError(self.env._("%s has no accepted supplier Proforma Invoice: accept the supplier's "
                                           "PI before creating its import LC.", order.name))
            if order.state != 'purchase':
                raise UserError(self.env._("%s is not a confirmed purchase order.", order.name))
            vals.setdefault('supplier_pi_id', pi.id)
            vals.setdefault('lc_type', order.lc_type or 'sight')
            vals.setdefault('tenor_days', order.lc_tenor_days if order.lc_type == 'usance' else 0)
            vals.setdefault('amount', order.amount_total)
            vals.setdefault('currency_id', order.currency_id.id)
            if vals.get('latest_shipment_date') and not vals.get('expiry_date'):
                vals['expiry_date'] = fields.Date.to_date(vals['latest_shipment_date']) + timedelta(
                    days=self.LC_PRESENTATION_DAYS)
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].with_company(order.company_id).next_by_code(
                    'purchase.import.lc') or '/'
        lcs = super().create(vals_list)
        for lc in lcs:
            lc.order_id.message_post(body=Markup(self.env._("Import LC %s created.")) % lc._get_html_link())
        lcs._set_products_billed_on_order()
        lcs._sync_linked_documents()
        return lcs

    # ---- documents linked from the purchase order and the company ------------------------------

    def _linked_document_sources(self):
        """The files the LC's Documents show without an upload, as (source, attachment, type, file
        name, company paper): the latest vendor quotation PDF of the PO (the quotation it was
        accepted from; the order printed by Odoo when the vendor uploaded none), the files of the
        accepted supplier PI, the company's papers"""
        self.ensure_one()
        lc = self.sudo()
        items = []
        quotation_type = self.env.ref('standardmh_import_lc.lc_document_type_vendor_quotation', raise_if_not_found=False)
        quotation = quotation_type and lc.order_id._lc_quotation_attachment()
        if quotation:
            items.append(('po_quotation', quotation, quotation_type, quotation.name, False))
        pi = lc.supplier_pi_id.filtered(lambda p: p.state == 'accepted') \
            or lc.order_id.supplier_pi_ids.filtered(lambda p: p.state == 'accepted')[:1]
        pi_type = self.env.ref('standardmh_import_lc.lc_document_type_supplier_pi', raise_if_not_found=False)
        if pi_type:
            for attachment in pi.attachment_ids.sorted('id'):
                items.append(('supplier_pi', attachment, pi_type, attachment.name, False))
        for paper in lc.company_id.lc_document_ids.filtered('file'):
            attachment = paper._attachment()
            if attachment:
                items.append(('company', attachment, paper.type_id, paper.file_name or attachment.name, paper))
        return items

    def _sync_linked_documents(self):
        """The Documents lines linked from the PO and the company, made and kept up to date. Once
        the LC is submitted to the bank, what it went with stays: a missing paper is added, none
        is replaced or removed."""
        Document = self.env['purchase.import.lc.document'].sudo().with_context(lc_linked_document=True)
        for lc in self.sudo().filtered(lambda l: l.state != 'cancelled'):
            frozen = lc.state not in ('draft', 'to_approve', 'approved')
            wanted = {}
            for source, attachment, doc_type, name, paper in lc._linked_document_sources():
                wanted[(source, paper.id if paper else attachment.id)] = (attachment, doc_type, name, paper)
            linked = lc.document_ids.filtered('source')
            existing = {}
            for document in linked:
                key = (document.source, document.company_document_id.id if document.source == 'company'
                       else document.source_attachment_id.id)
                if key in wanted and key not in existing:
                    existing[key] = document
                elif not frozen:
                    document.unlink()
            new = []
            for key, (attachment, doc_type, name, paper) in wanted.items():
                document = existing.get(key)
                values = {
                    'type_id': doc_type.id, 'file_name': name, 'source_checksum': attachment.checksum,
                    'file': base64.b64encode(bytes(attachment.raw or b'')).decode(),
                }
                if document:
                    if not frozen and document.source_checksum != attachment.checksum:
                        document.write(values)
                    continue
                new.append(dict(values, lc_id=lc.id, source=key[0], source_attachment_id=attachment.id,
                                company_document_id=paper.id if paper else False,
                                uploaded_by_id=attachment.create_uid.partner_id.id or False))
            if new:
                documents = Document.create(new)
                lc.message_post(body=self.env._(
                    "Linked on the Documents from the purchase order and the company: %s.",
                    ', '.join(f"{d.type_id.name} ({d.file_name})" for d in documents)))

    def _set_products_billed_on_order(self):
        """Imported items are billed on the ordered quantities (the bill comes with the LC documents,
        before the goods): a product of the LC's order still billed on the received quantities is
        switched, noted on the LC"""
        for lc in self:
            products = lc.order_id.order_line.product_id.product_tmpl_id.filtered(
                lambda t: t.purchase_method != 'purchase')
            if products:
                products.sudo().purchase_method = 'purchase'
                lc.message_post(body=self.env._(
                    "Bill control set to ordered quantities (imported items): %s.",
                    ', '.join(products.mapped('display_name'))))

    LC_PRESENTATION_DAYS = 21

    @api.onchange('latest_shipment_date')
    def _onchange_latest_shipment_date(self):
        """The expiry: the latest shipment date plus the presentation period (21 days)"""
        if self.latest_shipment_date:
            self.expiry_date = self.latest_shipment_date + timedelta(days=self.LC_PRESENTATION_DAYS)

    def write(self, vals):
        """The bank submission date: set by Submit to Bank, corrected by a Procurement Manager only
        (tracked in the chatter)"""
        if 'bank_submission_date' in vals and not self.env.su \
                and not self.env.user.has_group('VendorBid.group_supplies_approver') \
                and any(lc.bank_submission_date != fields.Date.to_date(vals['bank_submission_date']) for lc in self):
            raise UserError(self.env._("Only a Procurement Manager changes the bank submission date."))
        if 'actual_shipment_date' in vals and not self.env.su \
                and not self.env.user.has_group('VendorBid.group_supplies_reviewer'):
            raise UserError(self.env._("The procurement team (officers and managers) enters the actual shipment date."))
        return super().write(vals)

    @api.constrains('order_id', 'state')
    def _check_one_per_order(self):
        for lc in self.filtered(lambda l: l.state != 'cancelled'):
            if self.sudo().search_count([('order_id', '=', lc.order_id.id), ('state', '!=', 'cancelled'),
                                         ('id', '!=', lc.id)]):
                raise ValidationError(self.env._("%s already has an import LC.", lc.order_id.name))

    # ---- computes -------------------------------------------------------------------------------

    @api.depends('acceptance_date', 'lc_type', 'tenor_days')
    def _compute_maturity_date(self):
        for lc in self:
            start = lc.acceptance_date
            lc.maturity_date = start and (start + timedelta(days=lc.tenor_days or 0) if lc.lc_type == 'usance'
                                          else start)

    @api.depends('amount', 'margin_percent')
    def _compute_margin_amount(self):
        for lc in self:
            lc.margin_amount = lc.currency_id.round(lc.amount * (lc.margin_percent or 0.0) / 100.0) \
                if lc.currency_id else lc.amount * (lc.margin_percent or 0.0) / 100.0

    @api.depends('bank_id', 'company_id')
    def _compute_payment_journal_id(self):
        for lc in self:
            Journal = self.env['account.journal'].sudo()
            journal = Journal.browse()
            if lc.bank_id:
                journal = Journal.search([('type', '=', 'bank'), ('bank_account_id', '=', lc.bank_id.id),
                                          ('company_id', '=', lc.company_id.id)], limit=1)
            if not journal and lc.company_id:
                journal = Journal.search([('type', '=', 'bank'), ('company_id', '=', lc.company_id.id)], limit=1)
            lc.payment_journal_id = journal

    def _paid_payments(self):
        """The payments made against this LC: its own (margin, at sight, at maturity) and those of the
        PO's vendor bills (registered on the bill), posted"""
        self.ensure_one()
        lc = self.sudo()
        bills = lc.order_id.invoice_ids.filtered(lambda m: m.move_type == 'in_invoice' and m.state == 'posted')
        payments = lc.payment_ids | bills.matched_payment_ids | bills._get_reconciled_payments()
        return payments.filtered(lambda p: p.state in ('paid', 'reconciled') and p.payment_type == 'outbound')

    @api.depends('payment_ids.state', 'payment_ids.amount', 'amount', 'order_id.invoice_ids.payment_state')
    def _compute_paid(self):
        for lc in self:
            paid = 0.0
            payments = lc._paid_payments() if lc.id else self.env['account.payment']
            for payment in payments:
                paid += payment.currency_id._convert(payment.amount, lc.currency_id, lc.company_id,
                                                     payment.date or fields.Date.context_today(lc)) \
                    if payment.currency_id != lc.currency_id and lc.currency_id else payment.amount
            lc.payment_count = len(lc.sudo().payment_ids)
            lc.paid_amount = paid
            lc.paid_percent = min(100.0, paid * 100.0 / lc.amount) if lc.amount else 0.0
            lc.remaining_amount = max(0.0, lc.amount - paid)

    @api.depends_context('uid')
    @api.depends('state', 'approval_ids.state', 'bank_id', 'lc_number', 'discrepancy_note', 'lc_type',
                 'maturity_date', 'document_ids', 'payment_ids.state', 'margin_amount')
    def _compute_status_badge(self):
        _ = self.env._
        for lc in self:
            text, tone = dict(LC_STATES).get(lc.state, ''), 'info'
            if lc.state == 'draft':
                text, tone = _("Draft: to send for approval"), 'muted'
            elif lc.state == 'to_approve':
                lines = lc.approval_ids.filtered(lambda a: a.state != 'cancelled')
                step = lc.current_approval_id
                if step:
                    position = list(lines.sorted('sequence').ids).index(step.id) + 1 if step.id in lines.ids else 0
                    text = _("Waiting for approval: %(who)s (%(step)s, step %(n)s of %(total)s)",
                             who=step.user_id.name, step=step.name, n=position, total=len(lines))
                else:
                    text = _("Waiting for approval: a Procurement Manager")
                tone = 'warning'
            elif lc.state == 'approved':
                text, tone = _("Approved: to submit to the bank"), 'info'
            elif lc.state == 'submitted':
                bank = lc.bank_id.bank_name or lc.bank_id.display_name
                text = _("Submitted to %s: waiting for the bank to open it", bank) if bank \
                    else _("Submitted to the bank: waiting for it to open the LC")
                tone = 'info'
            elif lc.state == 'opened':
                supplier_docs = lc.document_ids.filtered('by_supplier')
                if supplier_docs:
                    text = _("Opened: %s shipping document(s) from the supplier, waiting for the bank's documents",
                             len(supplier_docs))
                else:
                    text = _("Opened: waiting for the shipment and its documents")
                tone = 'info'
            elif lc.state == 'docs_received':
                text = _("Documents received with discrepancies: to review") if lc.discrepancy_note \
                    else _("Documents received at the bank: to review and accept")
                tone = 'warning'
            elif lc.state == 'accepted':
                if lc.lc_type == 'usance':
                    text = _("Accepted: bill due on %s (usance)", lc.maturity_date) if lc.maturity_date \
                        else _("Accepted: bill due at maturity (usance)")
                else:
                    text = _("Accepted: payment at sight")
                tone = 'info'
            elif lc.state == 'paid':
                text, tone = _("Paid"), 'success'
            elif lc.state == 'cancelled':
                text, tone = _("Cancelled"), 'danger'
            lc.status_badge = text
            lc.status_badge_tone = tone

    @api.depends('document_ids.type_id')
    def _compute_document_count(self):
        lc_copy = self.env.ref('standardmh_import_lc.lc_document_type_lc_copy', raise_if_not_found=False)
        for lc in self:
            lc.document_count = len(lc.document_ids)
            lc.lc_copy_ids = lc.document_ids.filtered(lambda d: d.type_id == lc_copy)

    @api.depends_context('uid')
    @api.depends('approval_ids.state', 'state')
    def _compute_current_approval(self):
        super()._compute_current_approval()
        is_manager = self.env.user.has_group('VendorBid.group_supplies_approver')
        for lc in self:
            # no approval step configured: a Procurement Manager approves directly
            if lc.state == 'to_approve' and not lc.current_approval_id and is_manager:
                lc.can_approve = True

    # ---- approval -------------------------------------------------------------------------------

    def _check_state(self, *states):
        for lc in self:
            if lc.state not in states:
                labels = dict(LC_STATES)
                raise UserError(self.env._("%(lc)s is %(state)s: this needs %(states)s.", lc=lc.name,
                                           state=labels[lc.state], states=' / '.join(labels[s] for s in states)))

    def action_send_for_approval(self):
        self._check_state('draft')
        for lc in self:
            lc.sudo().state = 'to_approve'
            if not lc._start_approval():
                lc.sudo().message_post(body=self.env._(
                    "No LC Approval Step configured: a Procurement Manager approves it."))
        return True

    def action_approve(self):
        direct = self.filtered(lambda lc: lc.state == 'to_approve' and not lc.current_approval_id)
        if direct:
            if not self.env.user.has_group('VendorBid.group_supplies_approver'):
                raise UserError(self.env._("A Procurement Manager approves an LC without approval steps."))
            for lc in direct.sudo():
                lc.message_post(body=self.env._("Approved by %s.", self.env.user.name))
                lc._approval_done()
        return super(PurchaseImportLc, self - direct).action_approve()

    def _approval_template_xmlid(self):
        return 'standardmh_import_lc.mail_template_lc_approval_request'

    def _approval_done(self):
        self.ensure_one()
        self.state = 'approved'

    def _approval_rejected(self, reason):
        self.ensure_one()
        self.state = 'draft'

    # ---- the bank flow --------------------------------------------------------------------------

    def _open_step(self, step):
        self.ensure_one()
        titles = {
            'submit': self.env._("Submit %s to the Bank", self.name),
            'open': self.env._("%s Opened by the Bank", self.name),
            'docs': self.env._("Documents of %s Received", self.name),
            'accept': self.env._("Accept %s", self.name),
            'paid': self.env._("%s Paid", self.name),
        }
        return {
            'type': 'ir.actions.act_window',
            'name': titles[step],
            'res_model': 'purchase.import.lc.step.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_lc_id': self.id, 'default_step': step},
        }

    def action_submit_to_bank(self):
        self._check_state('approved')
        return self._open_step('submit')

    def action_mark_opened(self):
        self._check_state('submitted')
        return self._open_step('open')

    def action_documents_received(self):
        self._check_state('opened')
        return self._open_step('docs')

    def action_accept(self):
        self._check_state('docs_received')
        return self._open_step('accept')

    def action_mark_paid(self):
        self._check_state('accepted')
        return self._open_step('paid')

    def action_cancel(self):
        self.ensure_one()
        if self.state in ('paid', 'cancelled'):
            raise UserError(self.env._("A paid or cancelled LC is not cancelled."))
        return self.env['procurement.comment.wizard']._open(self, '_cancel', self.env._("Cancel %s", self.name),
                                                             self.env._("Cancel LC"))

    def _cancel(self, reason):
        self.ensure_one()
        if self.state in ('paid', 'cancelled'):
            raise UserError(self.env._("A paid or cancelled LC is not cancelled."))
        self._cancel_approval(self.env._("LC cancelled"))
        self.write({'state': 'cancelled', 'cancel_reason': reason})
        self.message_post(body=self.env._("Cancelled by %(user)s: %(reason)s", user=self.env.user.name, reason=reason))
        self.order_id.message_post(body=self.env._("Import LC %(lc)s cancelled: %(reason)s", lc=self.name, reason=reason))

    def _do_submit(self, bank, date=False, email=False, documents=None):
        """Submitted to the bank, on the day (the submission date). With the bank's LC email: the
        LC application (PDF, kept on the LC's Documents) and the chosen documents emailed to it."""
        self._check_state('approved')
        if not bank:
            raise UserError(self.env._("The issuing bank is required."))
        date = date or fields.Date.context_today(self)
        self._sync_linked_documents()  # the latest company papers go to the bank
        self.write({'state': 'submitted', 'bank_id': bank.id, 'bank_submission_date': date})
        if email:
            self._send_to_bank(email, self._bank_submission_documents() if documents is None else documents)
        else:
            self.message_post(body=self.env._(
                "Submitted to the bank without an email (no LC desk email on the bank account)."))

    def _bank_submission_documents(self):
        """The documents that go to the bank with the application: the LC's documents (the PO's
        quotation and PI, the company's papers, any uploaded), the application itself aside"""
        self.ensure_one()
        application = self.env.ref('standardmh_import_lc.lc_document_type_lc_application', raise_if_not_found=False)
        return self.sudo().document_ids.filtered(lambda d: d.type_id != application and d.file)._bank_order()

    def _render_application_pdf(self):
        self.ensure_one()
        return self.env['ir.actions.report'].sudo()._render_qweb_pdf(
            'standardmh_import_lc.action_report_lc_application', self.ids)[0]

    def _send_to_bank(self, email, documents):
        """The LC application (kept as the LC's LC Application document) and the documents to the
        bank's LC desk (queued), noted in the chatter"""
        self.ensure_one()
        lc = self.sudo()
        application_type = self.env.ref('standardmh_import_lc.lc_document_type_lc_application')
        pdf = lc._render_application_pdf()
        file_name = f"LC Application {lc.name.replace('/', '-')}.pdf"
        application = lc.document_ids.filtered(lambda d: d.type_id == application_type and not d.by_supplier)[:1]
        values = {'file': base64.b64encode(pdf).decode(), 'file_name': file_name}
        if application:
            application.write(values)
        else:
            application = self.env['purchase.import.lc.document'].sudo().create(
                dict(values, lc_id=lc.id, type_id=application_type.id))
        attachments = self.env['ir.attachment'].sudo()
        # created in the bank's order: the email lists its attachments by increasing id
        for document in application | documents._bank_order():
            source = document._attachments()[:1]
            if source:
                attachments |= source.copy({'name': document.file_name or document.type_id.name,
                                            'res_model': lc._name, 'res_id': lc.id, 'res_field': False})
        template = self.env.ref('standardmh_import_lc.mail_template_lc_bank_submission')
        template.sudo().with_context(lc_bank_account=lc.bank_id.account_number or '').send_mail(lc.id, email_values={
            'email_to': email,
            'email_from': get_smtp_server_email(self.env),
            'reply_to': self.env.user.email_formatted or lc.company_id.email_formatted or False,
            'attachment_ids': [fields.Command.set(attachments.ids)],
        })
        lc.message_post(body=self.env._("Application emailed to the bank (%(email)s) with: %(files)s.",
                                        email=email, files=', '.join(attachments.mapped('name'))))
        if not lc.bank_id.lc_email:
            lc.bank_id.lc_email = email  # the next LC to this bank proposes it

    def _do_open(self, lc_number, issue_date, expiry_date=False, lc_copy=None):
        self._check_state('submitted')
        if not lc_number or not issue_date:
            raise UserError(self.env._("The LC number and the issue date are required."))
        vals = {'state': 'opened', 'lc_number': lc_number, 'issue_date': issue_date}
        if expiry_date:
            vals['expiry_date'] = expiry_date
        self.write(vals)
        if lc_copy:
            # the wizard's Binary reads as a BinaryValue (the bytes); base64 text from code
            value = lc_copy[1]
            data = bytes(value) if isinstance(value, (bytes, bytearray, memoryview, BinaryValue)) \
                else base64.b64decode(value)
            document = self.env['purchase.import.lc.document'].create({
                'lc_id': self.id,
                'type_id': self.env.ref('standardmh_import_lc.lc_document_type_lc_copy').id,
                'file': base64.b64encode(data).decode(), 'file_name': lc_copy[0],
            })
            # the Shipment on Board asks for the LC copy too
            document._complete_shipment_activity(lc_copy[0], data)
        if not self.lc_copy_ids:
            self.message_post(body=self.env._("No LC copy uploaded: the supplier's email goes without it."))
        self.order_id.message_post(body=self.env._("Import LC %(lc)s opened: LC No. %(number)s.",
                                                   lc=self.name, number=lc_number))
        template = self.env.ref('standardmh_import_lc.mail_template_lc_opened', raise_if_not_found=False)
        # the LC copy under its own file name (the stored file is named after its field)
        attachments = self.env['ir.attachment']
        for copy in self.lc_copy_ids.sudo():
            attachments |= copy._attachments()[:1].copy({
                'name': copy.file_name or self.env._("LC Copy %s.pdf", self.lc_number),
                'res_model': self._name, 'res_id': self.id, 'res_field': False,
            })
        self._send_template(template, self.order_id.partner_id, attachments=attachments)
        self._create_margin_payment(issue_date)

    def _do_docs_received(self, date, note=False):
        self._check_state('opened')
        if not date:
            raise UserError(self.env._("The date the documents were received is required."))
        self.write({'state': 'docs_received', 'docs_received_date': date, 'discrepancy_note': note or False})

    def _do_accept(self, date):
        self._check_state('docs_received')
        if not date:
            raise UserError(self.env._("The acceptance date is required."))
        self.write({'state': 'accepted', 'acceptance_date': date})
        # the vendor bill now: paid at once at sight, due at the maturity (acceptance + tenor) for usance
        self._ensure_vendor_bill()
        self._update_bill_due_dates()
        self.order_id.message_post(body=self.env._("Import LC %(lc)s accepted: matures on %(date)s.",
                                                   lc=self.name, date=self.maturity_date))
        if self.lc_type == 'sight':
            # at sight: the bank pays on the acceptance, the rest of the LC value after the margin
            self._create_balance_payment(date)
            if self.state == 'accepted':
                self._schedule_maturity_reminder()
        else:
            self._schedule_maturity_reminder()

    def _do_paid(self, date=False, record_payment=False):
        """Paid. From the Mark Paid step (record_payment), what remains of the LC value is recorded
        as a payment of the LC first; when the vendor bills or the LC's payments paid it, nothing
        more is recorded"""
        self._check_state('accepted')
        date = date or fields.Date.context_today(self)
        if record_payment:
            self._create_balance_payment(date, mark_paid=False)
        self.write({'state': 'paid', 'payment_date': date})
        activity_type = self.env.ref('standardmh_import_lc.mail_activity_type_lc_maturity', raise_if_not_found=False)
        self.activity_ids.filtered(lambda a: a.activity_type_id == activity_type).action_feedback(
            feedback=self.env._("Paid"))

    # ---- after the acceptance -------------------------------------------------------------------

    def _vendor_bills(self):
        self.ensure_one()
        return self.order_id.invoice_ids.filtered(
            lambda m: m.move_type == 'in_invoice' and m.state in ('draft', 'posted'))

    def _update_bill_due_dates(self):
        """The PO's vendor bills fall due at the maturity"""
        for lc in self.filtered('maturity_date'):
            for bill in lc._vendor_bills().sudo():
                if bill.state == 'draft':
                    bill.write({'invoice_payment_term_id': False, 'invoice_date_due': lc.maturity_date})
                else:
                    bill.line_ids.filtered(lambda l: l.display_type == 'payment_term').with_context(
                        skip_readonly_check=True).write({'date_maturity': lc.maturity_date})
                    bill.with_context(skip_readonly_check=True).write({'invoice_date_due': lc.maturity_date})
                bill.message_post(body=Markup(self.env._("Due on %(date)s: the maturity of import LC %(lc)s.")) % {
                    'date': lc.maturity_date, 'lc': lc._get_html_link()})

    def _schedule_maturity_reminder(self):
        group = self.env.ref('VendorBid.group_supplies_approver')
        for lc in self.filtered('maturity_date'):
            days = lc.company_id.lc_maturity_reminder_days
            deadline = max(lc.maturity_date - timedelta(days=days), fields.Date.context_today(lc))
            managers = self.env['res.users'].sudo().search(
                [('all_group_ids', 'in', group.id), ('share', '=', False), ('company_ids', 'in', lc.company_id.id)])
            for user in managers:
                lc.activity_schedule(
                    'standardmh_import_lc.mail_activity_type_lc_maturity', date_deadline=deadline, user_id=user.id,
                    note=self.env._("%(lc)s (LC No. %(number)s) matures on %(date)s: %(amount)s %(currency)s.",
                                    lc=lc.name, number=lc.lc_number, date=lc.maturity_date, amount=lc.amount,
                                    currency=lc.currency_id.name))
            template = self.env.ref('standardmh_import_lc.mail_template_lc_maturity_reminder', raise_if_not_found=False)
            if template:
                lc._send_template(template, managers.partner_id)

    def _check_bills_paid(self):
        """An accepted LC whose PO bills are all paid is paid"""
        for lc in self.sudo().filtered(lambda l: l.state == 'accepted'):
            bills = lc._vendor_bills()
            if bills and all(b.state == 'posted' and b.payment_state in ('paid', 'in_payment') for b in bills):
                lc._do_paid()
                lc.message_post(body=self.env._("Paid: every vendor bill of %s is paid.", lc.order_id.name))

    # ---- the LC's payments (account.payment linked to the LC and its PO) ----------------------

    def _create_lc_payment(self, amount, kind, date, memo):
        """An outbound payment of the LC to the supplier, posted, linked to the LC and its PO: the
        margin the bank takes at the opening, or the rest (at sight, at maturity). Returns the
        payment, or nothing (noted on the LC) without a bank journal or an amount."""
        self.ensure_one()
        lc = self.sudo()
        if lc.currency_id.is_zero(amount) or amount < 0:
            return self.env['account.payment']
        journal = lc.payment_journal_id
        if not journal:
            lc.message_post(body=self.env._(
                "No bank journal: the %(kind)s payment of %(amount)s %(currency)s is not recorded. Set the "
                "Payment Journal and record it from Accounting.", kind=kind, amount=amount,
                currency=lc.currency_id.name))
            return self.env['account.payment']
        values = {
            'payment_type': 'outbound',
            'partner_type': 'supplier',
            'partner_id': lc.order_id.partner_id.commercial_partner_id.id,
            'amount': amount,
            'currency_id': lc.currency_id.id,
            'date': date or fields.Date.context_today(lc),
            'journal_id': journal.id,
            'memo': memo,
            'import_lc_id': lc.id,
            'purchase_order_id': lc.order_id.id,
            'lc_payment_kind': kind,
        }
        payment = self.env['account.payment'].sudo().with_company(lc.company_id).create(values)
        payment.action_post()
        link = payment._get_html_link()
        lc.message_post(body=Markup(self.env._("Payment %(payment)s recorded: %(memo)s.")) % {
            'payment': link, 'memo': memo})
        lc.order_id.message_post(body=Markup(self.env._("Payment %(payment)s of import LC %(lc)s: %(memo)s.")) % {
            'payment': link, 'lc': lc._get_html_link(), 'memo': memo})
        return payment

    def _set_margin_supplier(self):
        """The margins paid without a partner (before 20.0.1.7.0): on the supplier, like the rest of
        the LC, their journal items too"""
        for payment in self.sudo().payment_ids.filtered(lambda p: p.lc_payment_kind == 'margin' and not p.partner_id):
            supplier = payment.import_lc_id.order_id.partner_id.commercial_partner_id
            try:
                with self.env.cr.savepoint():
                    payment.with_company(payment.company_id).partner_id = supplier
                    move = payment.move_id
                    if move:
                        move.with_context(skip_readonly_check=True).partner_id = supplier
                        move.line_ids.filtered(lambda l: not l.partner_id).partner_id = supplier
                    self.env.flush_all()
            except UserError as error:  # a closed period: left as it is
                _logger.warning("Import LC margin %s: supplier not set: %s", payment.name, error)

    def _create_margin_payment(self, date):
        """The LC margin the bank takes when it opens the LC"""
        for lc in self:
            if lc.payment_ids.filtered(lambda p: p.lc_payment_kind == 'margin' and p.state != 'canceled'):
                continue
            lc._create_lc_payment(lc.margin_amount, 'margin', date, self.env._(
                "%(lc)s margin %(percent)s%% (LC No. %(number)s)", lc=lc.name,
                percent=f"{lc.margin_percent:g}", number=lc.lc_number or '-'))

    def _create_balance_payment(self, date, mark_paid=True):
        """What remains of the LC value (after the margin and any payment made) paid to the
        supplier through the bank, against the PO's vendor bill (no payment without it); a fully
        paid LC is paid"""
        for lc in self:
            lc._post_vendor_bills(date)
            lc.invalidate_recordset(['paid_amount', 'paid_percent', 'remaining_amount'])
            remaining = lc.currency_id.round(lc.amount - lc.paid_amount)
            label = self.env._("at sight") if lc.lc_type == 'sight' else self.env._("at maturity")
            lc._create_lc_payment(remaining, 'balance', date, self.env._(
                "%(lc)s payment %(when)s (LC No. %(number)s)", lc=lc.name, when=label, number=lc.lc_number or '-'))
            lc._match_payments_with_bills()
            lc.invalidate_recordset(['paid_amount', 'paid_percent', 'remaining_amount'])
            if mark_paid and lc.state == 'accepted' and lc.currency_id.is_zero(lc.remaining_amount):
                lc._do_paid(date)
                lc.message_post(body=self.env._("Paid: the LC value is paid in full."))

    def _post_vendor_bills(self, date):
        """The PO's vendor bill, made when missing and posted: what the LC's payment pays"""
        self.ensure_one()
        self._ensure_vendor_bill(required=True)
        for bill in self._vendor_bills().sudo().filtered(lambda b: b.state == 'draft'):
            if not bill.invoice_date:
                bill.invoice_date = date or fields.Date.context_today(self)
            bill.action_post()
            bill.message_post(body=Markup(self.env._("Posted for the payment of import LC %s.")) % self._get_html_link())

    def _match_payments_with_bills(self):
        """The LC's payments, the margin included, matched with the PO's posted vendor bills: the
        bills show paid, the payments show their bill"""
        self.ensure_one()
        lc = self.sudo().with_context(import_lc_settling=True)
        bills = lc._vendor_bills().filtered(lambda b: b.state == 'posted')
        payments = lc.payment_ids.filtered(lambda p: p.state in ('paid', 'reconciled'))
        if not bills or not payments:
            return
        lines = (bills | payments.move_id).line_ids.filtered(
            lambda l: l.account_id.account_type == 'liability_payable' and l.parent_state == 'posted'
            and not l.reconciled)
        for account in lines.account_id:
            account_lines = lines.filtered(lambda l: l.account_id == account)
            if account_lines.filtered('debit') and account_lines.filtered('credit'):
                account_lines.reconcile()
        # also without a journal entry (no outstanding account on the journal): the link alone
        bills.write({'matched_payment_ids': [Command.link(payment.id) for payment in payments]})

    def action_match_vendor_bill(self):
        """A paid LC whose payments are on no vendor bill (paid before 20.0.1.6.0): the bill made,
        posted and matched with them"""
        for lc in self:
            lc._check_state('paid')
            lc._post_vendor_bills(lc.payment_date)
            lc._match_payments_with_bills()

    @api.depends('state', 'payment_ids.invoice_ids')
    def _compute_payments_unmatched(self):
        for lc in self:
            payments = lc.sudo().payment_ids.filtered(lambda p: p.state in ('paid', 'reconciled'))
            lc.payments_unmatched = lc.state == 'paid' and any(not p.invoice_ids for p in payments)

    def _ensure_vendor_bill(self, required=False):
        """The vendor bill of the PO, made now (draft) when there is none (the imported items are
        billed on the ordered quantities). None can be made: noted on the LC, or refused when the
        bill is required (a payment)"""
        for lc in self:
            if lc._vendor_bills():
                continue
            try:
                with self.env.cr.savepoint():
                    lc.order_id.sudo().with_company(lc.company_id).action_create_invoice()
            except UserError as error:
                if required:
                    raise UserError(self.env._(
                        "%(lc)s cannot be paid without a vendor bill of %(order)s, and none could be made: %(reason)s",
                        lc=lc.name, order=lc.order_id.name, reason=error.args[0])) from error
                lc.message_post(body=self.env._("No vendor bill made at the acceptance: %s", error.args[0]))
                continue
            bills = lc._vendor_bills()
            for bill in bills:
                bill.message_post(body=Markup(self.env._("Made for import LC %s.")) % lc._get_html_link())
            if bills:
                lc.message_post(body=Markup(self.env._("Vendor bill %s made from the purchase order.")) %
                                Markup(', ').join(b._get_html_link() for b in bills))

    def action_view_payments(self):
        self.ensure_one()
        payments = self.sudo().payment_ids
        action = {
            'type': 'ir.actions.act_window',
            'name': self.env._("Payments of %s", self.name),
            'res_model': 'account.payment',
            'view_mode': 'list,form',
            'domain': [('id', 'in', payments.ids)],
            'context': {'create': False},
        }
        if len(payments) == 1:
            action.update({'view_mode': 'form', 'views': [(False, 'form')], 'res_id': payments.id})
        return action

    @api.model
    def _portal_states(self):
        """The supplier sees its LC on the portal from the opening"""
        return ('opened', 'docs_received', 'accepted', 'paid')

    def _portal_upload_document(self, doc_type, file_name, data, note, partner):
        """A shipping document from the supplier (portal): a document line, the buyer and the
        managers told, the Shipment on Board's Upload Document activity of that document done"""
        self.ensure_one()
        lc = self.sudo()
        if lc.state not in ('opened', 'docs_received', 'accepted'):
            raise UserError(self.env._("Documents are uploaded once the LC is opened."))
        if not doc_type or not doc_type.supplier_upload:
            raise UserError(self.env._("Choose the document type."))
        document = self.env['purchase.import.lc.document'].sudo().create({
            'lc_id': lc.id, 'type_id': doc_type.id, 'file': base64.b64encode(data).decode(),
            'file_name': file_name, 'note': note or False, 'uploaded_by_id': partner.id, 'by_supplier': True,
        })
        template = self.env.ref('standardmh_import_lc.mail_template_lc_document_uploaded', raise_if_not_found=False)
        lc._send_template(template, lc._procurement_recipients(lc.order_id), ctx={
            'document_type': doc_type.name, 'file_name': file_name, 'note': note})
        document._complete_shipment_activity(file_name, data)
        bill_of_lading = self.env.ref('standardmh_import_lc.lc_document_type_bill_of_lading', raise_if_not_found=False)
        shipping_set = self.env.ref('standardmh_import_lc.lc_document_type_shipping_set', raise_if_not_found=False)
        if doc_type and doc_type in (bill_of_lading, shipping_set) and not lc.actual_shipment_date:
            # the Bill of Lading (alone or in the whole set): the goods are on board
            lc.actual_shipment_date = fields.Date.context_today(lc)
        return document

    def _portal_url(self):
        self.ensure_one()
        return self.order_id.get_base_url() + self.order_id.get_portal_url(anchor='import_lc')

    # ---- views ----------------------------------------------------------------------------------

    def action_view_order(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'purchase.order', 'view_mode': 'form',
                'res_id': self.order_id.id}

    def _compute_bill_count(self):
        for lc in self:
            lc.bill_count = len(lc._vendor_bills())

    def action_view_bills(self):
        self.ensure_one()
        bills = self._vendor_bills()
        if not bills:
            # Odoo's action_view_invoice fails without a bill (no context on its close action)
            raise UserError(self.env._(
                "%(order)s has no vendor bill yet: create it from the purchase order (Create Bill), "
                "once the goods are received (or billed on the ordered quantities).", order=self.order_id.name))
        return self.order_id.action_view_invoice(bills)


class PurchaseImportLcDocumentType(models.Model):
    _name = 'purchase.import.lc.document.type'
    _description = 'Import LC Document Type'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    name = fields.Char(required=True, translate=True)
    supplier_upload = fields.Boolean(string='Supplier Uploads', help="The supplier can upload it on the portal")
    match_keywords = fields.Char(
        string='Matches', help="Comma-separated words matching the import transfers' Upload Document activities "
                               "(e.g. B/L, Bill of Lading); the name when empty")
    company_document = fields.Boolean(
        string='Company Paper',
        help="A paper of the company every LC needs (IRC, ERC, TIN, BIN, bond licence...): uploaded once on the "
             "company (Company Papers smart button) and linked on each import LC")
    active = fields.Boolean(default=True)

    def _matches(self, text):
        self.ensure_one()
        text = (text or '').lower()
        keywords = [k.strip().lower() for k in (self.match_keywords or self.name).split(',') if k.strip()]
        return any(k in text for k in keywords)


class PurchaseImportLcDocument(models.Model):
    _name = 'purchase.import.lc.document'
    _description = 'Import LC Document'
    _order = 'upload_date desc, id desc'

    lc_id = fields.Many2one('purchase.import.lc', required=True, index=True, ondelete='cascade')
    order_id = fields.Many2one(related='lc_id.order_id', store=True)
    type_id = fields.Many2one('purchase.import.lc.document.type', string='Document', required=True)
    file = fields.Binary(required=True, attachment=True)
    file_name = fields.Char()
    uploaded_by_id = fields.Many2one('res.partner', string='Uploaded By', readonly=True,
                                     default=lambda self: self.env.user.partner_id)
    by_supplier = fields.Boolean(readonly=True)
    upload_date = fields.Datetime(string='Uploaded On', readonly=True, default=fields.Datetime.now)
    note = fields.Char()
    # filled from the purchase order or the company (not uploaded on the LC), kept up to date
    source = fields.Selection(
        [('po_quotation', "PO: Vendor Quotation"), ('supplier_pi', "PO: Supplier PI"), ('company', "Company Paper")],
        string='Linked From', readonly=True,
        help="Copied from the purchase order (its latest vendor quotation PDF, its accepted Proforma Invoice) or "
             "from the company's papers, without an upload")
    source_attachment_id = fields.Many2one('ir.attachment', readonly=True, ondelete='set null')
    company_document_id = fields.Many2one('res.company.lc.document', string='Company Paper', readonly=True,
                                          ondelete='set null')
    source_checksum = fields.Char(readonly=True)
    # the order the documents go to the bank in: the LC application, the vendor quotation, the
    # supplier PI, the company's papers (IRC, ERC, BIN, TIN, bond licence), then any other
    # document, each group by its type's sequence
    bank_position = fields.Integer(compute='_compute_bank_position', store=True)

    @api.depends('type_id.sequence', 'type_id.company_document')
    def _compute_bank_position(self):
        first = []
        for xmlid in ('lc_document_type_lc_application', 'lc_document_type_vendor_quotation',
                      'lc_document_type_supplier_pi'):
            doc_type = self.env.ref(f'standardmh_import_lc.{xmlid}', raise_if_not_found=False)
            if doc_type:
                first.append(doc_type.id)
        for document in self:
            doc_type = document.type_id
            group = first.index(doc_type.id) if doc_type.id in first else (3 if doc_type.company_document else 4)
            document.bank_position = group * 10000 + (doc_type.sequence or 0)

    def _bank_order(self):
        """The documents in the order they go to the bank (`bank_position`)"""
        return self.sorted(lambda d: (d.bank_position, d.id))

    def _attachments(self):
        """The ir.attachment of each document's file (for an email)"""
        if not self:
            return self.env['ir.attachment']
        return self.env['ir.attachment'].sudo().search(
            [('res_model', '=', self._name), ('res_field', '=', 'file'), ('res_id', 'in', self.ids)])

    def _complete_shipment_activity(self, file_name, data):
        """The PO's import Shipment on Board transfer asks for this document (an open Upload
        Document activity whose summary matches the type): the file attached there, the activity
        done; the whole set in one file: all the activities it matches. Nothing when no activity
        matches."""
        shipping_set = self.env.ref('standardmh_import_lc.lc_document_type_shipping_set', raise_if_not_found=False)
        upload_type = self.env.ref('mail.mail_activity_data_upload_document', raise_if_not_found=False)
        ship_type = self.env.ref('standard_group_demo.pkg_picking_type_import_ship', raise_if_not_found=False)
        for document in self.sudo():
            pickings = document.order_id.picking_ids.filtered(lambda p: p.state not in ('cancel',))
            if ship_type:
                pickings = pickings.filtered(lambda p: p.picking_type_id == ship_type)
            activities = pickings.activity_ids.filtered(
                lambda a: a.activity_type_id == upload_type and document.type_id._matches(a.summary))
            for activity in activities if document.type_id == shipping_set else activities[:1]:
                attachment = self.env['ir.attachment'].sudo().create({
                    'name': file_name, 'raw': data, 'res_model': 'stock.picking', 'res_id': activity.res_id,
                })
                activity.action_feedback(
                    feedback=self.env._("%(type)s uploaded by the supplier (import LC %(lc)s).",
                                        type=document.type_id.name, lc=document.lc_id.name),
                    attachment_ids=attachment.ids)

    @api.model_create_multi
    def create(self, vals_list):
        documents = super().create(vals_list)
        for document in documents.filtered(lambda d: not d.source):
            document.lc_id.message_post(body=self.env._("%(type)s uploaded by %(who)s.", type=document.type_id.name,
                                                        who=document.uploaded_by_id.name))
        return documents
