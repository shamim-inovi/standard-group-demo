import re

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import format_date

from ..utils.mail_utils import get_smtp_server_email

# what a vendor can add under its product lines on the portal (Freight with an FOB price, to make
# it CFR/CIF; Marine insurance with a CFR price, to make it CIF...)
CHARGE_TYPES = [
    ('freight', 'Freight'),
    ('insurance', 'Marine insurance'),
    ('inland', 'Inland transport'),
    ('packing', 'Packing'),
    ('documentation', 'Documentation / bank charges'),
    ('other', 'Other'),
]
PDF_MAX_SIZE = 10 * 1024 * 1024
# what the vendor gives on the portal: the procurement team does not change it on a quotation still
# compared (the vendor does, with Edit on the portal)
VB_VENDOR_FIELDS = {
    'partner_id', 'currency_id', 'incoterm_id', 'incoterm_location', 'payment_term_id', 'lc_type',
    'lc_tenor_days', 'date_planned', 'warrenty_period', 'note', 'vb_offer_validity', 'vb_port_of_loading',
    'vb_mill', 'vb_lead_time_days', 'claim_tolerance', 'order_line',
}
VB_VENDOR_LINE_FIELDS = {
    'product_id', 'product_qty', 'uom_id', 'price_unit', 'discount', 'tax_ids', 'name', 'date_planned',
    'vb_vendor_spec', 'vb_charge_type', 'delivery_charge',
}
# once the quotation is the purchase order (accepted): what the vendor quoted stays as quoted, but
# the dates move with the receipts (Odoo writes the lines' date_planned when a receipt is rescheduled)
VB_VENDOR_PO_FIELDS = VB_VENDOR_FIELDS - {'date_planned'}
VB_VENDOR_PO_LINE_FIELDS = VB_VENDOR_LINE_FIELDS - {'date_planned'}


class PurchaseOrder(models.Model):
    """The vendor's quotation on the portal: saved as a draft the vendor keeps editing, then
    confirmed by the vendor (only then the procurement team sees it), charges under the product
    lines, and the vendor's own quotation PDF, one revision per upload"""
    _inherit = 'purchase.order'

    vb_vendor_confirmed = fields.Boolean(
        string='Sent by the Vendor', default=True, copy=False, index=True, tracking=True,
        help="A quotation made on the portal stays the vendor's draft, hidden from the requisition's "
             "quotations, until the vendor confirms it")
    vb_vendor_confirmed_date = fields.Datetime(string='Sent On', copy=False, readonly=True)
    vb_quotation_pdf_ids = fields.Many2many(
        'ir.attachment', 'vb_purchase_quotation_pdf_rel', 'order_id', 'attachment_id',
        string="Vendor's Quotation PDF", copy=False,
        help="The quotation documents the vendor uploaded on the portal, one per revision (the latest last)")
    vb_vendor_locked = fields.Boolean(
        compute='_compute_vb_vendor_locked',
        help="A vendor's quotation (a requisition's), still compared or the purchase order it became: what "
             "the vendor gave is read-only for the procurement team")
    vb_quotation_pdf_count = fields.Integer(string="Vendor's PDFs", compute='_compute_vb_quotation_pdf_count')
    vb_vendor_editable = fields.Boolean(compute='_compute_vb_vendor_editable')
    # more of the vendor's offer, given on the portal (20.0.1.41.0)
    vb_offer_validity = fields.Date(string='Offer Valid Until', copy=False, tracking=True)
    vb_port_of_loading = fields.Char(string='Port of Loading', copy=False, tracking=True)
    vb_mill = fields.Char(string='Manufacturer / Mill', copy=False, tracking=True)
    vb_lead_time_days = fields.Integer(string='Lead Time (days)', copy=False, tracking=True,
                                       help="Production and shipment, from the order, as quoted by the vendor")
    # every change the vendor makes on the portal is a new version (v1, v2...), kept as a snapshot
    vb_has_questions = fields.Boolean(string='Vendor Asked', copy=False, index=True,
                                      help="The vendor wrote on its quotation (a question, mostly)")
    vb_version = fields.Integer(string='Version', copy=False, readonly=True, default=0)
    vb_version_ids = fields.One2many('vb.quotation.version', 'order_id', string='Versions', copy=False)
    vb_amount_products = fields.Monetary(string='Products', compute='_compute_vb_amounts')
    vb_amount_charges = fields.Monetary(string='Charges', compute='_compute_vb_amounts')

    @api.depends('rfp_id.state', 'state', 'recommended')
    def _compute_vb_vendor_editable(self):
        for order in self:
            order.vb_vendor_editable = order._vb_vendor_editable()

    def _vb_vendor_editable(self):
        """The vendor may still change it: a quotation of a requisition open for quotations, not
        recommended, accepted nor cancelled"""
        self.ensure_one()
        return bool(self.rfp_id) and self.rfp_id.state in ('approved', 'reopened') \
            and self.state in ('draft', 'sent') and not self.recommended

    @api.depends('rfp_id', 'state')
    def _compute_vb_vendor_locked(self):
        for order in self:
            order.vb_vendor_locked = order._vb_is_vendor_locked()

    def _vb_is_vendor_locked(self):
        """What the vendor gave is read-only: on a requisition's quotation still compared, and on the
        purchase order it became (accepted: being approved, confirmed, locked)"""
        self.ensure_one()
        return bool(self.rfp_id) and self.state in ('draft', 'sent', 'to approve', 'purchase', 'done')

    def _vb_is_vendor_po(self):
        self.ensure_one()
        return bool(self.rfp_id) and self.state in ('to approve', 'purchase', 'done')

    def _vb_check_vendor_fields(self, fnames, line=False):
        """The procurement team cannot change what the vendor gave on a quotation still compared
        (the vendor changes it, Edit on the portal), nor on the purchase order it became. The portal
        and the demo quotations write as superuser; Choose / Clear of a manager pass
        vb_allow_vendor_edit"""
        if self.env.su or self.env.context.get('vb_allow_vendor_edit') or not fnames:
            return
        po_fields = VB_VENDOR_PO_LINE_FIELDS if line else VB_VENDOR_PO_FIELDS
        if self.filtered(lambda o: o._vb_is_vendor_po()) and set(fnames) & po_fields:
            raise UserError(self.env._(
                "This purchase order comes from the vendor's quotation on the portal: the terms, prices and "
                "lines the vendor gave cannot be changed here. Ask the vendor for a revised quotation."))
        if self.filtered(lambda o: o._vb_is_vendor_locked() and not o._vb_is_vendor_po()):
            raise UserError(self.env._(
                "This quotation was filled by the vendor on the portal: its terms, prices and lines cannot be "
                "changed here while it is compared. Ask the vendor to change it (Edit on the portal)."))

    def write(self, vals):
        # the state checked before the write: a confirmation or a reset to draft goes through
        self._vb_check_vendor_fields(set(vals) & VB_VENDOR_FIELDS)
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        """A new quotation comes with its lines: the lock is for changes once it exists (the
        records returned without the context, so later changes are checked)"""
        orders = super(PurchaseOrder, self.with_context(vb_allow_vendor_edit=True)).create(vals_list)
        return orders.with_env(self.env)

    @api.depends('vb_quotation_pdf_ids')
    def _compute_vb_quotation_pdf_count(self):
        for order in self:
            order.vb_quotation_pdf_count = len(order.vb_quotation_pdf_ids)

    def action_vb_view_quotation_pdfs(self):
        """The vendor's quotation PDFs (smart button), the latest first"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Vendor's Quotation PDFs of %s", self.name),
            'res_model': 'ir.attachment',
            'view_mode': 'list,form',
            'views': [(self.env.ref('VendorBid.vb_quotation_pdf_view_list').id, 'list'), (False, 'form')],
            'domain': [('id', 'in', self.vb_quotation_pdf_ids.ids)],
            'context': {'create': False, 'delete': False},
        }

    @api.depends('order_line.price_subtotal', 'order_line.vb_charge_type')
    def _compute_vb_amounts(self):
        for order in self:
            charges = order.order_line.filtered('vb_charge_type')
            order.vb_amount_charges = sum(charges.mapped('price_subtotal'))
            order.vb_amount_products = sum((order.order_line - charges).mapped('price_subtotal'))

    @api.depends('amount_total_cc', 'incoterm_id', 'company_id', 'order_line.vb_charge_type')
    def _compute_amount_landed_cc(self):
        """The insurance or the freight the vendor adds as a charge is in its price already: no
        estimate for it on top (else as VendorBid's landed cost)"""
        for order in self:
            company = order.company_id or self.env.company
            code = (order.incoterm_id.code or '').upper()
            charges = set(order.order_line.mapped('vb_charge_type'))
            rate = 0.0
            if code in self.INSURANCE_INCOTERMS and 'insurance' not in charges:
                rate += company.vb_insurance_percent
            if code in self.FREIGHT_INCOTERMS and 'freight' not in charges:
                rate += company.vb_freight_percent
            order.amount_landed_cc = order.amount_total_cc * (1 + rate / 100)

    def _vb_follow_reviewers(self):
        """Who raised the requisition and its reviewer follow the vendor's quotation: they get the
        vendor's questions and messages (the portal chatter)"""
        for order in self.filtered('rfp_id'):
            users = order.rfp_id.create_uid | order.rfp_id.review_by
            partners = users.filtered(lambda u: not u.share).partner_id
            # and the vendor, for the answers
            partners |= order.partner_id
            order.message_subscribe(partner_ids=partners.ids)

    def message_post(self, **kwargs):
        """A message of the vendor on its quotation (a question, mostly): the procurement team
        sees it on the requisition too (the quotation may be a draft, hidden there) and gets an
        activity to answer it from the quotation's chatter"""
        message = super().message_post(**kwargs)
        if len(self) == 1 and self.rfp_id and message.message_type == 'comment' and message.author_id \
                and message.author_id.commercial_partner_id == self.partner_id.commercial_partner_id:
            self._vb_vendor_message_posted(message)
        return message

    def _vb_vendor_message_posted(self, message):
        self.ensure_one()
        self.sudo().vb_has_questions = True
        rfp = self.rfp_id.sudo()
        link = Markup('<a href="/odoo/purchase/%s">%s</a>') % (self.id, self.name)
        # a message (not a note), so it shows in a bubble like the procurement team's; the
        # requisition's followers are its internal users (the vendor is never one of them)
        rfp.with_context(mail_post_autofollow=False).message_post(
            body=Markup('%s<p class="small text-muted mb-0">%s %s · %s</p>') % (
                message.body, self.env._("On quotation"), link,
                self.env._("reply to this message to answer the vendor")),
            message_type='comment', subtype_xmlid='mail.mt_comment', author_id=message.author_id.id)
        users = (rfp.create_uid | rfp.review_by).filtered(lambda u: not u.share and u.active)
        summary = self.env._("Answer the vendor's question")
        open_ones = self.sudo().activity_ids.filtered(lambda a: a.summary == summary)
        for user in users - open_ones.user_id:
            self.sudo().activity_schedule(
                'mail.mail_activity_data_todo', user_id=user.id, summary=summary,
                note=message.body)

    def _vb_vendor_confirm(self):
        """The vendor sends its draft: now one of the requisition's quotations, the reviewer told"""
        for order in self.filtered(lambda o: not o.vb_vendor_confirmed):
            if not order.order_line.filtered(lambda l: not l.vb_charge_type):
                raise UserError(self.env._("Give your prices before sending the quotation."))
            order._vb_check_delivery_date()
            order.write({'vb_vendor_confirmed': True, 'vb_vendor_confirmed_date': fields.Datetime.now()})
            order.vb_version_ids[:1].sent = True
            order.message_post(body=self.env._("Version %s sent by the vendor for review.", order.vb_version))
            order._vb_notify_reviewer()

    def _vb_check_delivery_date(self):
        """The vendor's delivery date is not later than the requisition's required date"""
        for order in self.filtered(lambda o: o.rfp_id.required_date and o.date_planned):
            if order.date_planned.date() > order.rfp_id.required_date:
                raise UserError(self.env._(
                    "Your delivery date (%(delivery)s) cannot be later than the date the requisition is "
                    "required by (%(required)s).",
                    delivery=format_date(self.env, order.date_planned.date()),
                    required=format_date(self.env, order.rfp_id.required_date)))

    def _vb_vendor_withdraw(self):
        """The vendor takes its sent quotation back to change it (Edit on the portal): a draft
        again, so off the requisition's quotations and the RFQ lists until the vendor sends it again"""
        for order in self.filtered(lambda o: o.vb_vendor_confirmed and o.rfp_id):
            order.vb_vendor_confirmed = False
            order.message_post(body=self.env._(
                "Version %s taken back by the vendor for changes: hidden from the requisition until sent again.",
                order.vb_version))

    def _vb_notify_reviewer(self):
        self.ensure_one()
        if self.env.context.get('vb_demo_no_mail'):
            return
        rfp = self.rfp_id
        template = self.env.ref('VendorBid.email_template_model_purchase_order_rfq_submission',
                                raise_if_not_found=False)
        if not template:
            return
        template.sudo().with_context(rfp_number=rfp.rfp_number, company_name=self.company_id.name).send_mail(
            self.id, email_values={
                'email_from': get_smtp_server_email(self.env),
                'email_to': rfp.create_uid.email or rfp.create_uid.login,
                'subject': self.env._("New Quotation Submission for %s", rfp.rfp_number),
            })

    def _vb_add_quotation_pdf(self, file_name, content):
        """A revision of the vendor's quotation PDF (bytes): kept on the quotation, posted in its
        chatter (so the order's Documents folder files it too)"""
        self.ensure_one()
        if not content:
            return False
        if len(content) > PDF_MAX_SIZE:
            raise UserError(self.env._("The PDF is larger than 10 MB."))
        if not content.startswith(b'%PDF'):
            raise UserError(self.env._("Upload your quotation as a PDF file."))
        revision = len(self.vb_quotation_pdf_ids) + 1
        attachment = self.env['ir.attachment'].sudo().create({
            'name': '%s - vendor quotation %d.pdf' % (self.name, revision),
            'raw': content,
            'mimetype': 'application/pdf',
            'res_model': 'purchase.order',
            'res_id': self.id,
            'description': file_name or False,
        })
        self.vb_quotation_pdf_ids = [fields.Command.link(attachment.id)]
        self.message_post(body=self.env._("Quotation PDF %(revision)s uploaded by the vendor (%(file)s).",
                                          revision=revision, file=file_name or attachment.name),
                          attachment_ids=attachment.ids)
        return attachment

    def _vb_new_version(self, pdf=False):
        """A new version of the quotation, after the vendor changed it on the portal: its number
        and a snapshot of what it said then (prices, its specifications, charges, terms, total)"""
        self.ensure_one()
        version = self.vb_version + 1
        self.vb_version = version
        record = self.env['vb.quotation.version'].sudo().create({
            'order_id': self.id,
            'version': version,
            'sent': self.vb_vendor_confirmed,
            'amount_total': self.amount_total,
            'currency_id': self.currency_id.id,
            'summary': self._vb_version_summary(),
            'attachment_id': pdf.id if pdf else False,
        })
        if version > 1:
            self.message_post(body=self.env._("Version %s saved by the vendor.", version))
        return record

    def _vb_version_summary(self):
        """The quotation as it stands, as a small HTML table (the version's snapshot)"""
        self.ensure_one()
        return self.env['ir.qweb']._render('VendorBid.vb_quotation_version_summary', {'order': self})


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    @api.model_create_multi
    def create(self, vals_list):
        # a receipt of a product not on the order adds its line (Odoo, bypass_move_update): allowed
        if not self.env.context.get('bypass_move_update'):
            orders = self.env['purchase.order'].browse({vals.get('order_id') for vals in vals_list if vals.get('order_id')})
            orders._vb_check_vendor_fields({'order_line'})
        return super().create(vals_list)

    def write(self, vals):
        self.order_id._vb_check_vendor_fields(set(vals) & VB_VENDOR_LINE_FIELDS, line=True)
        return super().write(vals)

    def unlink(self):
        self.order_id._vb_check_vendor_fields({'order_line'})
        return super().unlink()


class SuppliesRfp(models.Model):
    _inherit = 'supplies.rfp'

    def _vb_questioned_quotations(self):
        """The quotations (the vendors' drafts too) whose vendor wrote to the procurement team"""
        self.ensure_one()
        return self.env['purchase.order'].sudo().search(
            [('rfp_id', '=', self.id), ('vb_has_questions', '=', True), ('state', '!=', 'cancel')])

    def message_post(self, **kwargs):
        """An answer sent from the requisition (Send message, not Log note) goes to the vendor who
        asked: on its quotation, the vendor's only thread"""
        message = super().message_post(**kwargs)
        if len(self) == 1 and not self.env.context.get('vb_no_forward'):
            self._vb_forward_answer(message)
        return message

    def _vb_forward_answer(self, message):
        comment = self.env.ref('mail.mt_comment', raise_if_not_found=False)
        author_users = message.author_id.user_ids
        if message.message_type != 'comment' or message.subtype_id != comment \
                or not author_users or all(user.share for user in author_users):
            return
        quotations = self._vb_questioned_quotations()
        if not quotations:
            return
        # the vendor's question it answers (a reply to its copy here), else the only vendor who asked
        target = self.env['purchase.order']
        if message.parent_id:
            ids = [int(i) for i in re.findall(r'/odoo/purchase/(\d+)', str(message.parent_id.body or ''))]
            target = quotations.filtered(lambda q: q.id in ids)
        if not target and len(quotations) == 1:
            target = quotations
        if not target:
            links = Markup(', ').join(Markup('<a href="/odoo/purchase/%s">%s</a>') % (q.id, q.name) for q in quotations)
            self.sudo().with_context(vb_no_forward=True).message_post(
                body=Markup('%s %s') % (self.env._(
                    "Several vendors asked questions: this message was not sent to any of them. Answer each "
                    "one from its quotation:"), links),
                subtype_xmlid='mail.mt_note')
            return
        for quotation in target:
            attachments = message.attachment_ids.sudo()
            copies = self.env['ir.attachment'].sudo()
            for attachment in attachments:
                copies |= attachment.copy({'res_model': 'purchase.order', 'res_id': quotation.id})
            quotation.sudo().message_post(
                body=message.body, author_id=message.author_id.id, message_type='comment',
                subtype_xmlid='mail.mt_comment', attachment_ids=copies.ids)


class VbQuotationVersion(models.Model):
    """A version of a vendor's quotation: each change on the portal makes one"""
    _name = 'vb.quotation.version'
    _description = "Vendor Quotation Version"
    _order = 'version desc, id desc'

    order_id = fields.Many2one('purchase.order', string='Quotation', required=True, ondelete='cascade', index=True)
    version = fields.Integer(required=True)
    name = fields.Char(compute='_compute_name')
    sent = fields.Boolean(string='Sent for Review',
                          help="The quotation was sent to the procurement team in this version (else a draft)")
    amount_total = fields.Monetary(string='Total')
    currency_id = fields.Many2one('res.currency')
    summary = fields.Html(sanitize=False, readonly=True)
    attachment_id = fields.Many2one('ir.attachment', string='Quotation PDF', ondelete='set null')

    @api.depends('order_id.name', 'version')
    def _compute_name(self):
        for record in self:
            record.name = '%s v%d' % (record.order_id.name or '', record.version)


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    vb_charge_type = fields.Selection(
        CHARGE_TYPES, string='Charge', copy=True,
        help="A charge the vendor added under its product lines (freight, insurance...), not a product")
    vb_vendor_spec = fields.Text(
        string="Vendor's Specification",
        help="What the vendor offers on this line when it differs from the requisition (grade, GSM, size, "
             "brand, origin...), written on the portal")
