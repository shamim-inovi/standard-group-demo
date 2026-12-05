import io
from datetime import timedelta

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import format_date
from odoo.tools.mimetypes import guess_mimetype
from odoo.tools.pdf import merge_pdf

from .sale_type import SALE_TYPES

EXPORT_STATUSES = [
    ('pending', "Documents Pending"),
    ('ready', "Ready to Send"),
    ('sent', "Sent to Buyer"),
    ('amendment', "Amendment Requested"),
    ('accepted', "Accepted"),
    ('paid', "Paid"),
]

# the documents of the order, in the order they come: (key, file field, what triggers the activity)
ORDER_DOCUMENTS = ('customer_po', 'btb_lc', 'ud', 'up')


class SaleOrder(models.Model):
    """A deemed export: the customer's PO, the back-to-back LC, the UD and the UP uploaded (an
    activity asks for each in turn), a Mushok 6.3 per invoice, then all the documents sent to
    the buyer in one PDF and the buyer's acceptance, until the payment."""
    _name = 'sale.order'
    _inherit = ['sale.order', 'deemed.document.activity.mixin']

    sale_type = fields.Selection(
        SALE_TYPES, string="Sale Type", tracking=True,
        compute='_compute_sale_type', store=True, readonly=False, precompute=True,
        help="Deemed Export: a local sale against a back-to-back LC to an exporter (customer PO, "
             "LC, UD, UP and Mushok asked for, documents sent to the buyer for acceptance).")
    customer_po_date = fields.Date(string="Customer PO Date", copy=False)
    customer_po_file = fields.Binary(string="Customer PO", attachment=True, copy=False)
    customer_po_filename = fields.Char(copy=False)
    btb_lc_file = fields.Binary(string="LC Copy", attachment=True, copy=False)
    btb_lc_filename = fields.Char(copy=False)
    ud_file = fields.Binary(string="UD Copy", attachment=True, copy=False)
    ud_filename = fields.Char(copy=False)
    up_number = fields.Char(string="UP No", copy=False, help="Utilization Permission")
    up_date = fields.Date(string="UP Date", copy=False)
    up_file = fields.Binary(string="UP Copy", attachment=True, copy=False)
    up_filename = fields.Char(copy=False)

    export_stage = fields.Selection(
        [('sent', "Sent to Buyer"), ('amendment', "Amendment Requested"), ('accepted', "Accepted")],
        copy=False, readonly=True)
    export_status = fields.Selection(
        EXPORT_STATUSES, string="Export Status", compute='_compute_export_status', store=True,
        tracking=True, index='btree_not_null')
    export_missing = fields.Text(string="Missing", compute='_compute_export_missing',
                                 help="What is missing before the documents can be sent to the buyer")
    export_sent_date = fields.Date(string="Documents Sent On", copy=False, readonly=True)
    amendment_reason = fields.Text(string="Amendment Asked", copy=False, readonly=True)
    acceptance_date = fields.Date(string="Acceptance Date", copy=False, tracking=True)
    maturity_date = fields.Date(
        string="Maturity Date", copy=False, compute='_compute_maturity_date', store=True, readonly=False,
        help="When the bank pays: the acceptance date (LC at sight), or the payment term's tenor "
             "from the acceptance or the delivery date (usance LC).")
    export_documents_id = fields.Many2one('ir.attachment', string="Document Set (PDF)", copy=False, readonly=True)
    buyer_qty_recorded = fields.Boolean(
        string="Buyer's Quantities Recorded", copy=False, readonly=True,
        help="The buyer reported the quantities it received (Amendment Requested > Quantity mismatch)")
    shortage_credit_note_ids = fields.Many2many(
        'account.move', 'sale_order_shortage_credit_note_rel', 'order_id', 'move_id',
        string="Shortage Credit Notes", copy=False, readonly=True,
        help="Credit notes of the quantities delivered but not received by the buyer")

    @api.depends('partner_id')
    def _compute_sale_type(self):
        for order in self:
            order.sale_type = order.partner_id.commercial_partner_id.sale_type or order.sale_type or 'local'

    @api.depends('sale_type', 'state', 'export_stage', 'customer_po_file', 'btb_lc_file', 'ud_file', 'up_file',
                 'delivery_status', 'invoice_status', 'order_line.invoice_lines.move_id.state',
                 'order_line.invoice_lines.move_id.payment_state', 'order_line.invoice_lines.move_id.mushok_file',
                 'shortage_credit_note_ids.state')
    def _compute_export_status(self):
        for order in self:
            if order.sale_type != 'deemed_export' or order.state != 'sale':
                order.export_status = False
                continue
            missing = order._export_missing_documents()
            invoices = order._export_invoices()
            if invoices and order.invoice_status == 'invoiced' \
                    and all(move.payment_state in ('paid', 'in_payment') for move in invoices):
                order.export_status = 'paid'
            elif order.export_stage:
                order.export_status = order.export_stage
            else:
                order.export_status = 'pending' if missing else 'ready'

    @api.depends('export_status')
    def _compute_export_missing(self):
        for order in self:
            order.export_missing = order.export_status in ('pending', 'amendment') \
                and '\n'.join(order._export_missing_documents()) or False

    @api.depends('acceptance_date', 'payment_term_id')
    def _compute_maturity_date(self):
        for order in self:
            term = order.payment_term_id
            start = order.acceptance_date
            if term.lc_type == 'usance' and term.lc_tenor_basis in ('delivery', 'challan'):
                done = order._export_deliveries().mapped('date_done')
                start = max(done).date() if done else start
            if start and term.lc_type == 'usance':
                order.maturity_date = start + timedelta(days=term.lc_tenor_days)
            elif start and not term.lc_type and term:
                # no LC term on the payment term: its own days (e.g. 90 days) from the acceptance
                order.maturity_date = start + timedelta(days=max(term.line_ids.mapped('nb_days') or [0]))
            else:
                order.maturity_date = start

    def _export_invoices(self):
        self.ensure_one()
        return self.order_line.invoice_lines.move_id.filtered(
            lambda m: m.move_type == 'out_invoice' and m.state == 'posted').sorted(lambda m: (m.invoice_date, m.id))

    def _export_deliveries(self):
        self.ensure_one()
        return self.picking_ids.filtered(
            lambda p: p.state == 'done' and p.picking_type_code == 'outgoing').sorted(lambda p: (p.date_done, p.id))

    def _export_missing_documents(self):
        """What the order lacks before its documents go to the buyer: a list of texts"""
        self.ensure_one()
        labels = {
            'customer_po': self.env._("Customer PO"),
            'btb_lc': self.env._("LC copy"),
            'ud': self.env._("UD copy"),
            'up': self.env._("UP copy"),
        }
        missing = [labels[key] for key in ORDER_DOCUMENTS if not self[f'{key}_file']]
        if self.delivery_status != 'full':
            missing.append(self.env._("Delivery of the whole order"))
        if self.invoice_status != 'invoiced':
            missing.append(self.env._("Invoice of the whole order"))
        missing += [self.env._("Mushok 6.3 of %s", move.name) for move in self._export_invoices()
                    if not move.mushok_file]
        missing += [self.env._("Post the shortage credit note %s", move.name or move.ref or '')
                    for move in self.shortage_credit_note_ids if move.state == 'draft']
        return missing

    # ---- activities ----------------------------------------------------------------------

    def _deemed_sync_activities(self):
        """Ask for the next document (an Upload Document activity), close those uploaded"""
        today = fields.Date.context_today(self)
        for order in self:
            if order.sale_type != 'deemed_export' or order.state == 'cancel':
                order._deemed_cancel(ORDER_DOCUMENTS)
                continue
            user = order.user_id
            lc_deadline = (order.pi_date + timedelta(days=order.lc_open_days)) if order.pi_date and order.lc_open_days \
                else today + timedelta(days=7)
            steps = [
                ('customer_po', True, self.env._("Upload Customer PO"), today + timedelta(days=3)),
                ('btb_lc', bool(order.pi_number), self.env._("Upload Back-to-Back LC"), lc_deadline),
                ('ud', bool(order.btb_lc_file), self.env._("Upload UD (Utilization Declaration)"),
                 today + timedelta(days=7)),
                ('up', bool(order.ud_file), self.env._("Collect & Upload UP (Utilization Permission)"),
                 today + timedelta(days=7)),
            ]
            for key, due, summary, deadline in steps:
                if order[f'{key}_file']:
                    order._deemed_done(key)
                elif due:
                    order._deemed_schedule(key, summary, deadline, user)

    _DEEMED_TRIGGERS = {'sale_type', 'state', 'pi_number', 'customer_po_file', 'btb_lc_file', 'ud_file', 'up_file'}

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        labels = self._deemed_file_labels()
        for order, vals in zip(orders, vals_list):
            if uploaded := {f: label for f, label in labels.items() if vals.get(f)}:
                order._deemed_file_copies(uploaded)
        orders.filtered(lambda o: o.sale_type == 'deemed_export')._deemed_sync_activities()
        return orders

    def _deemed_file_labels(self):
        return {
            'customer_po_file': self.env._("Customer PO"),
            'btb_lc_file': self.env._("LC Copy"),
            'ud_file': self.env._("UD Copy"),
            'up_file': self.env._("UP Copy"),
        }

    def write(self, vals):
        res = super().write(vals)
        uploaded = {f: label for f, label in self._deemed_file_labels().items() if vals.get(f)}
        if uploaded and not self.env.context.get('deemed_no_file_copy'):
            self._deemed_file_copies(uploaded)
        if self._DEEMED_TRIGGERS & set(vals):
            self.filtered(lambda o: o.sale_type == 'deemed_export' or o.activity_ids.filtered('deemed_doc_key')
                          )._deemed_sync_activities()
        return res

    # ---- documents to the buyer ----------------------------------------------------------

    def _export_pi_pdf(self):
        """The PI the buyer opened the LC against: the Master PI the order is merged into, else
        the order's latest PI version (its PDF kept), else the PI printed now"""
        self.ensure_one()
        if self.master_pi_id:
            return self._export_render('bd_proforma_invoice.action_report_master_pi_bd', self.master_pi_id)
        version = self._latest_pi_version()
        if version.attachment_id:
            return bytes(version.attachment_id.raw)
        return self._export_render('bd_proforma_invoice.action_report_proforma_invoice_bd', self)

    def _export_render(self, report, records):
        content, report_format = self.env['ir.actions.report']._render_qweb_pdf(report, records.ids)
        return content if report_format == 'pdf' else None  # html in test mode

    @api.model
    def _export_file_pdf(self, value, name):
        """An uploaded file (a BinaryValue) as a PDF: a PDF as it is, an image converted"""
        raw = bytes(value)
        mimetype = guess_mimetype(raw)
        if mimetype == 'application/pdf':
            return raw
        if mimetype.startswith('image/'):
            from PIL import Image  # noqa: PLC0415
            buffer = io.BytesIO()
            image = Image.open(io.BytesIO(raw)).convert('RGB')
            # an A4 page wide (8.27 inches)
            image.save(buffer, 'PDF', resolution=max(image.width / 8.27, 72))
            return buffer.getvalue()
        raise UserError(self.env._("%s: upload a PDF or an image to merge it with the documents.", name))

    def _export_document_parts(self):
        """The documents sent to the buyer, in order: a list of (name, pdf). The PI (or the Master
        PI), the customer PO, the LC, the UD and the UP, then the delivery challans, the invoices
        and their Mushok 6.3."""
        self.ensure_one()
        pi_name = (self.env._("Master PI %s", self.master_pi_id.pi_number) if self.master_pi_id
                   else self.env._("Proforma Invoice"))
        parts = [(pi_name, self._export_pi_pdf())]
        for field, label in self._deemed_file_labels().items():
            if self[field]:
                parts.append((label, self._export_file_pdf(self[field], label)))
        for picking in self._export_deliveries():
            parts += [
                (self.env._("Delivery Challan %s", picking.name),
                 self._export_render('bd_proforma_invoice.action_report_delivery_challan_bd', picking)),
                (self.env._("Packing List %s", picking.name),
                 self._export_render('bd_proforma_invoice.action_report_packing_list_bd', picking)),
            ]
        parts += [(self.env._("Invoice %s", m.name), self._export_render('account.account_invoices', m))
                  for m in self._export_invoices()]
        parts += [(self.env._("Mushok 6.3 of %s", m.name), self._export_file_pdf(m.mushok_file, m.name))
                  for m in self._export_invoices()]
        parts += [(self.env._("Credit Note %s (short received)", m.name), self._export_render('account.account_invoices', m))
                  for m in self.shortage_credit_note_ids.filtered(lambda m: m.state == 'posted')]
        return parts

    def action_send_export_documents(self):
        """One PDF of the PI (or Master PI), the customer PO, LC, UD and UP, the delivery challans,
        the invoices and the Mushoks, emailed
        to the buyer: the order then waits for the buyer's acceptance"""
        self.ensure_one()
        if self.sale_type != 'deemed_export' or self.state != 'sale':
            raise UserError(self.env._("Only a confirmed deemed export order sends its documents."))
        if missing := self._export_missing_documents():
            raise UserError(self.env._("Before sending the documents:\n- %s", '\n- '.join(missing)))
        parts = self._export_document_parts()
        # reports are html in test mode: left out
        pdf = merge_pdf([content for __, content in parts if content and content.startswith(b'%PDF')])
        name = self.env._("Documents %(order)s.pdf", order=self.name.replace('/', '-'))
        self.export_documents_id = self.env['ir.attachment'].create({
            'name': name, 'raw': pdf, 'mimetype': 'application/pdf', 'res_model': self._name, 'res_id': self.id})
        sent = self.export_documents_id.copy({'res_model': 'mail.compose.message', 'res_id': 0})
        ctx = {
            'default_model': 'sale.order',
            'default_res_ids': self.ids,
            'default_composition_mode': 'comment',
            'default_email_layout_xmlid': 'mail.mail_notification_layout_with_responsible_signature',
            'mark_export_documents_sent': True,
        }
        composer = self.env['mail.compose.message'].with_context(ctx).create({
            'model': 'sale.order',
            'res_ids': str(self.ids),
            'composition_mode': 'comment',
            'message_type': 'comment',
            'subject': self.env._("Delivery documents: %(ref)s - %(company)s",
                                  ref=self.btb_lc_number or self.client_order_ref or self.name,
                                  company=self.company_id.name),
            'body': self._export_mail_body([name for name, __ in parts]),
            'partner_ids': [Command.set(self.partner_id.ids)],
            'attachment_ids': [Command.set(sent.ids)],
        })
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Send Documents to the Buyer"),
            'res_model': 'mail.compose.message',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'res_id': composer.id,
            'target': 'new',
            'context': ctx,
        }

    def _export_mail_body(self, names):
        ref = self.client_order_ref or self.name
        lc = self.env._(" against back-to-back LC %(lc)s dated %(date)s", lc=self.btb_lc_number,
                        date=format_date(self.env, self.btb_lc_date)) if self.btb_lc_number else ''
        return Markup('<p>%s</p><p>%s</p><ul>%s</ul><p>%s</p>') % (
            self.env._("Dear %s,", self.partner_id.name),
            self.env._("The goods of your order %(ref)s%(lc)s are delivered. Please find attached, in one PDF:",
                       ref=ref, lc=lc),
            Markup('').join(Markup('<li>%s</li>') % name for name in names),
            self.env._("Kindly check the delivered quantities and accept the documents, or let us know "
                       "what to amend."))

    def message_post(self, **kwargs):
        if self.env.context.get('mark_export_documents_sent'):
            self.filtered(lambda o: o.export_status in ('ready', 'amendment', 'sent')).write({
                'export_stage': 'sent',
                'export_sent_date': fields.Date.context_today(self),
            })
        return super().message_post(**kwargs)

    # ---- quantity mismatch: what the buyer received ----------------------------------------

    def _export_goods_lines(self):
        """The delivered goods of the order (not the delivery charge)"""
        self.ensure_one()
        return self.order_line.filtered(lambda l: not l.display_type and not l.is_delivery and l.qty_delivered)

    def _create_shortage_credit_note(self, shortages):
        """A draft credit note of the quantities delivered but not received by the buyer.
        `shortages`: {sale.order.line: short quantity}. Not linked to the order lines (it would
        make them invoiceable again): linked to the order and to its last invoice instead."""
        self.ensure_one()
        invoice = self._export_invoices()[-1:]
        names = ', '.join(line.product_id.display_name for line in shortages)
        move = self.env['account.move'].with_company(self.company_id).create({
            'move_type': 'out_refund',
            'partner_id': self.partner_invoice_id.id,
            'partner_shipping_id': self.partner_shipping_id.id,
            'currency_id': self.currency_id.id,
            'fiscal_position_id': self.fiscal_position_id.id,
            'invoice_user_id': self.user_id.id,
            'invoice_origin': self.name,
            'reversed_entry_id': invoice.id or False,
            'ref': self.env._("Short received: %(order)s (%(products)s)", order=self.name, products=names),
            'invoice_line_ids': [Command.create({
                'product_id': line.product_id.id,
                'name': self.env._("%(name)s - short received", name=line.name),
                'quantity': qty,
                'product_uom_id': line.product_uom_id.id,
                'price_unit': line.price_unit,
                'discount': line.discount,
                'tax_ids': [Command.set(line.tax_ids.ids)],
            }) for line, qty in shortages.items()],
        })
        self.shortage_credit_note_ids = [Command.link(move.id)]
        return move

    def action_view_shortage_credit_notes(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_move_out_refund_type')
        moves = self.shortage_credit_note_ids
        if len(moves) == 1:
            action.update({'views': [(False, 'form')], 'view_mode': 'form', 'res_id': moves.id})
        else:
            action['domain'] = [('id', 'in', moves.ids)]
        action['context'] = {'default_move_type': 'out_refund'}
        return action

    def _export_stage_wizard(self, mode, name):
        self.ensure_one()
        if self.export_status != 'sent':
            raise UserError(self.env._("Send the documents to the buyer first."))
        return {
            'type': 'ir.actions.act_window',
            'name': name,
            'res_model': 'sale.export.stage.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_order_id': self.id, 'default_mode': mode},
        }

    def action_export_accepted(self):
        return self._export_stage_wizard('accepted', self.env._("Buyer Accepted"))

    def action_export_amendment(self):
        return self._export_stage_wizard('amendment', self.env._("Amendment Requested"))
