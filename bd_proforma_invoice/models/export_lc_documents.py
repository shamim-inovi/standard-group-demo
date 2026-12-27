from datetime import timedelta

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import format_date
from odoo.tools.pdf import merge_pdf

from .sale_order_export import EXPORT_STATUSES

# the documents of every LC, in the order they come: activity key -> file field
LC_DOCUMENTS = {'btb_lc': 'lc_file', 'ud': 'ud_file', 'up': 'up_file'}


class SaleExportLc(models.Model):
    """The documents of the LC and what became of them, once for all its orders: the LC copy, the
    UD and the UP here, and one customer PO for the orders of a Master PI; the deliveries and the
    invoices (and the customer PO without a Master PI) of each order. One PDF of them all goes to the buyer, who accepts it (or asks for an amendment), until the payment."""
    _inherit = 'sale.export.lc'

    ud_number = fields.Char(string="UD No", copy=False, help="Utilization Declaration (BGMEA / BKMEA)")
    ud_date = fields.Date(string="UD Date", copy=False)
    ud_file = fields.Binary(string="UD Copy", attachment=True, copy=False)
    ud_filename = fields.Char(copy=False)
    up_number = fields.Char(string="UP No", copy=False, help="Utilization Permission")
    up_date = fields.Date(string="UP Date", copy=False)
    up_file = fields.Binary(string="UP Copy", attachment=True, copy=False)
    up_filename = fields.Char(copy=False)
    customer_po_file = fields.Binary(string="Customer PO", attachment=True, copy=False,
                                     help="One for all the orders of the Master PI")
    customer_po_filename = fields.Char(copy=False)
    order_customer_po = fields.Boolean(compute='_compute_order_customer_po',
                                       help="A customer PO is uploaded on one of its orders")
    document_problems = fields.Text(compute='_compute_document_problems', store=True,
                                    help="The files that cannot be merged with the documents")

    export_stage = fields.Selection(
        [('sent', "Sent to Buyer"), ('amendment', "Amendment Requested"), ('accepted', "Accepted")],
        copy=False, readonly=True)
    export_status = fields.Selection(
        EXPORT_STATUSES, string="Status", compute='_compute_export_status', store=True, tracking=True,
        index='btree_not_null')
    export_missing = fields.Text(string="Missing", compute='_compute_export_missing',
                                 help="What is missing before the documents can be sent to the buyer, and for which order")
    export_sent_date = fields.Date(string="Documents Sent On", copy=False, readonly=True)
    amendment_reason = fields.Text(string="Amendment Asked", copy=False, readonly=True)
    acceptance_date = fields.Date(string="Acceptance Date", copy=False, tracking=True)
    maturity_date = fields.Date(
        string="Maturity Date", copy=False, compute='_compute_maturity_date', store=True, readonly=False,
        help="When the bank pays: the acceptance date (LC at sight), or the LC's tenor from the "
             "acceptance or the last delivery (usance LC).")
    export_documents_id = fields.Many2one('ir.attachment', string="Document Set (PDF)", copy=False, readonly=True)
    shortage_credit_note_ids = fields.Many2many(
        'account.move', string="Shortage Credit Notes", compute='_compute_shortage_credit_notes')

    # ---- status --------------------------------------------------------------------------

    @api.depends('order_ids.customer_po_file')
    def _compute_order_customer_po(self):
        for lc in self:
            lc.order_customer_po = any(order.customer_po_file for order in lc.sudo().order_ids)

    @api.depends('lc_file', 'ud_file', 'up_file', 'customer_po_file')
    def _compute_document_problems(self):
        for lc in self:
            lc.document_problems = '\n'.join(filter(None, (
                lc._deemed_file_problem(field) for field in lc._deemed_file_labels()))) or False

    @api.depends('export_stage', 'lc_file', 'ud_file', 'up_file', 'customer_po_file', 'document_problems',
                 'order_ids.state', 'order_ids.sale_type', 'order_ids.master_pi_id', 'order_ids.customer_po_file', 'order_ids.customer_po_problem',
                 'order_ids.delivery_status', 'order_ids.invoice_status',
                 'order_ids.order_line.invoice_lines.move_id.state',
                 'order_ids.order_line.invoice_lines.move_id.payment_state',
                 'order_ids.order_line.invoice_lines.move_id.mushok_file',
                 'order_ids.order_line.invoice_lines.move_id.mushok_problem',
                 'order_ids.shortage_credit_note_ids.state')
    def _compute_export_status(self):
        for lc in self:
            orders = lc._active_orders()
            if 'deemed_export' not in orders.mapped('sale_type'):
                lc.export_status = False
                continue
            invoices = lc._export_invoices()
            if invoices and all(order.invoice_status == 'invoiced' for order in orders) \
                    and all(move.payment_state in ('paid', 'in_payment') for move in invoices):
                lc.export_status = 'paid'
            elif lc.export_stage:
                lc.export_status = lc.export_stage
            else:
                lc.export_status = 'pending' if lc._export_missing_documents() else 'ready'

    @api.depends('export_status', 'document_problems', 'order_ids.delivery_progress')
    def _compute_export_missing(self):
        for lc in self:
            lc.export_missing = lc.export_status in ('pending', 'amendment') \
                and '\n'.join(lc._export_missing_documents()) or False

    @api.depends('acceptance_date', 'lc_type', 'tenor_days', 'tenor_basis', 'order_ids.payment_term_id')
    def _compute_maturity_date(self):
        for lc in self:
            start = lc.acceptance_date
            if not start:
                lc.maturity_date = lc.maturity_date
                continue
            term = lc._active_orders()[:1].payment_term_id
            lc_type, days, basis = (lc.lc_type, lc.tenor_days, lc.tenor_basis) if lc.lc_type \
                else (term.lc_type, term.lc_tenor_days, term.lc_tenor_basis)
            if lc_type == 'usance':
                if basis in ('delivery', 'challan') and (done := lc._export_deliveries().mapped('date_done')):
                    start = max(done).date()
                lc.maturity_date = start + timedelta(days=days)
            elif not lc_type and term:
                # no LC term on the payment term: its own days (e.g. 90 days) from the acceptance
                lc.maturity_date = start + timedelta(days=max(term.line_ids.mapped('nb_days') or [0]))
            else:
                lc.maturity_date = start

    @api.depends('order_ids.shortage_credit_note_ids')
    def _compute_shortage_credit_notes(self):
        for lc in self:
            lc.shortage_credit_note_ids = lc.sudo().order_ids.shortage_credit_note_ids

    def _is_locked(self):
        return super()._is_locked() or self.export_stage in ('sent', 'accepted') or self.export_status == 'paid'

    def _is_empty(self):
        return super()._is_empty() and not any(self.sudo()[name] for name in (
            'ud_number', 'ud_date', 'up_number', 'up_date', 'export_stage'))

    _MERGE_FILES = ('lc_file', 'ud_file', 'up_file', 'customer_po_file')

    def _export_invoices(self):
        """The invoices of its orders, each once: a consolidated one counts for all of them"""
        return self._active_orders()._export_invoices()

    def _export_deliveries(self):
        return self._active_orders()._export_deliveries()

    def _master_pi_without_po(self):
        """The Master PIs that lack their customer PO: one covers all the orders of a Master PI,
        uploaded here or on any of them"""
        lc = self.sudo()
        orders = lc._active_orders().filtered(lambda o: o.sale_type == 'deemed_export')
        return orders.master_pi_id.filtered(lambda pi: not lc.customer_po_file and not any(
            order.customer_po_file for order in pi.order_ids))

    def _export_missing_documents(self):
        """What the LC lacks before its documents go to the buyer: a list of texts, those of an
        order after its number"""
        self.ensure_one()
        lc = self.sudo()
        labels = lc._deemed_file_labels()
        missing = [labels[field] for field in LC_DOCUMENTS.values() if not lc[field]]
        missing += [self.env._("Customer PO (one for all the orders of Master PI %s)", pi.pi_number)
                    for pi in lc._master_pi_without_po()]
        missing += (lc.document_problems or '').splitlines()
        for order in lc._active_orders():
            missing += ['%s: %s' % (order.name, text) for text in order._export_missing_documents()]
        for move in lc._export_invoices():
            if not move.mushok_file:
                missing.append(self.env._(
                    "%(orders)s: Mushok 6.3 of %(invoice)s", invoice=move.name,
                    orders=', '.join((move.invoice_line_ids.sale_line_ids.order_id & lc.order_ids).mapped('name'))))
            elif move.mushok_problem:
                missing.append(move.mushok_problem)
        return missing

    # ---- uploads and activities ------------------------------------------------------------

    def _deemed_file_labels(self):
        return {
            'lc_file': self.env._("LC Copy"),
            'ud_file': self.env._("UD Copy"),
            'up_file': self.env._("UP Copy"),
            'customer_po_file': self.env._("Customer PO"),
        }

    def _deemed_sync_activities(self):
        """Ask for the LC, the UD and the UP in turn, once for all the orders, and for the customer
        PO of a Master PI (Upload Document activities), and close those uploaded. Each can be
        uploaded before it is asked for."""
        today = fields.Date.context_today(self)
        for lc in self:
            orders = lc._active_orders()
            if 'deemed_export' not in orders.mapped('sale_type') or lc.export_stage in ('sent', 'accepted'):
                lc._deemed_cancel()
                continue
            if lc._master_pi_without_po():
                lc._deemed_schedule('customer_po', self.env._("Upload Customer PO (one for the Master PI)"),
                                    today + timedelta(days=3), lc.user_id)
            elif orders.master_pi_id:
                lc._deemed_done('customer_po')
            else:
                lc._deemed_cancel(['customer_po'])
            first = orders[:1]
            pi_date = first.master_pi_id.pi_date or first.pi_date
            lc_deadline = pi_date + timedelta(days=first.lc_open_days) if pi_date and first.lc_open_days \
                else today + timedelta(days=7)
            steps = [
                ('btb_lc', True, self.env._("Upload Back-to-Back LC"), lc_deadline),
                ('ud', bool(lc.lc_file), self.env._("Upload UD (Utilization Declaration)"), today + timedelta(days=7)),
                ('up', bool(lc.ud_file), self.env._("Collect & Upload UP (Utilization Permission)"),
                 today + timedelta(days=7)),
            ]
            for key, due, summary, deadline in steps:
                if lc[LC_DOCUMENTS[key]]:
                    lc._deemed_done(key)
                elif due:
                    lc._deemed_schedule(key, summary, deadline, lc.user_id)

    def _deemed_copy_uploads(self, uploaded, orders=None):
        """A copy of the files in the LC's chatter, and in each order's (so in its Documents folder)"""
        if orders is None:
            self._deemed_file_copies(uploaded)
        names = {'lc_file': 'btb_lc_file', 'ud_file': 'ud_file', 'up_file': 'up_file',
                 'customer_po_file': 'master_customer_po_file'}
        for lc in self:
            (lc._active_orders() if orders is None else orders)._deemed_file_copies(
                {names[field]: label for field, label in uploaded.items() if lc[field]})

    @api.model_create_multi
    def create(self, vals_list):
        lcs = super().create(vals_list)
        for lc in lcs:
            # the UD number typed for the PI
            if not lc.ud_number and (order := lc._active_orders().filtered('ud_number')[:1]):
                lc.write({'ud_number': order.ud_number, 'ud_date': order.ud_date})
            if not self.env.context.get('deemed_no_file_copy') and (
                    uploaded := {f: label for f, label in lc._deemed_file_labels().items() if lc[f]}):
                lc._deemed_copy_uploads(uploaded)
        lcs._deemed_sync_activities()
        return lcs

    def write(self, vals):
        res = super().write(vals)
        uploaded = {f: label for f, label in self._deemed_file_labels().items() if vals.get(f)}
        if uploaded and not self.env.context.get('deemed_no_file_copy'):
            self._deemed_copy_uploads(uploaded)
        if {'lc_file', 'ud_file', 'up_file', 'customer_po_file', 'export_stage'} & set(vals):
            self._deemed_sync_activities()
        return res

    @api.model
    def _open_for(self, orders):
        before = {lc: lc.order_ids for lc in orders.sudo().export_lc_id}
        lc = super()._open_for(orders)
        lc.sudo()._deemed_sync_activities()
        if lc.sudo().order_ids - before.get(lc.sudo(), lc.sudo().order_ids):
            # orders joined: each has a copy of the LC's files
            lc.sudo()._deemed_copy_uploads(lc._deemed_file_labels(), orders=lc._active_orders())
        return lc

    # ---- documents to the buyer ------------------------------------------------------------

    def _export_document_parts(self):
        """The documents sent to the buyer, in order: a list of (name, pdf). The Master PI (or the
        PI of each order), the customer POs, the LC, the UD and the UP; the challans and packing
        lists order by order; then each invoice, its Mushok 6.3 and the shortage credit notes."""
        self.ensure_one()
        lc = self.sudo()
        orders = lc._active_orders()
        several = len(orders) > 1
        labels = lc._deemed_file_labels()

        def named(text, order):
            return '%s %s' % (text, order.name) if several else text

        parts = [(self.env._("Master PI %s", pi.pi_number),
                  lc._deemed_render('bd_proforma_invoice.action_report_master_pi_bd', pi)) for pi in orders.master_pi_id]
        parts += [(named(self.env._("Proforma Invoice"), order), order._export_pi_pdf())
                  for order in orders if not order.master_pi_id]
        # one customer PO for a Master PI, on the LC or on one of its orders: each file once
        customer_pos = [(self.env._("Customer PO"), lc.customer_po_file)] if lc.customer_po_file else []
        for order in orders.filtered('customer_po_file'):
            if bytes(order.customer_po_file) not in [bytes(value) for __, value in customer_pos]:
                customer_pos.append((named(self.env._("Customer PO"), order), order.customer_po_file))
        parts += [(name, lc._export_file_pdf(value, name)) for name, value in customer_pos]
        parts += [(labels[field], lc._export_file_pdf(lc[field], labels[field]))
                  for field in LC_DOCUMENTS.values() if lc[field]]
        for order in orders:
            for picking in order._export_deliveries():
                parts += [
                    (self.env._("Delivery Challan %s", picking.name),
                     lc._deemed_render('bd_proforma_invoice.action_report_delivery_challan_bd', picking)),
                    (self.env._("Packing List %s", picking.name),
                     lc._deemed_render('bd_proforma_invoice.action_report_packing_list_bd', picking)),
                ]
        invoices = lc._export_invoices()
        parts += [(self.env._("Invoice %s", m.name), lc._deemed_render('account.account_invoices', m)) for m in invoices]
        parts += [(self.env._("Mushok 6.3 of %s", m.name), lc._export_file_pdf(m.mushok_file, m.name)) for m in invoices]
        parts += [(self.env._("Credit Note %s (short received)", m.name), lc._deemed_render('account.account_invoices', m))
                  for m in orders.shortage_credit_note_ids.filtered(lambda m: m.state == 'posted')]
        return parts

    def _merge_document_parts(self, parts):
        try:
            # reports are html in test mode: left out
            return merge_pdf([content for __, content in parts if content and content.startswith(b'%PDF')])
        except Exception as error:
            raise UserError(self.env._(
                "The documents could not be merged in one PDF. Upload again the last file you changed.\n(%s)", error)) from error

    def action_send_documents(self):
        """One PDF of all the documents of the LC, emailed to the buyer: the LC then waits for the
        buyer's acceptance"""
        self.ensure_one()
        self.check_access('write')
        orders = self._active_orders()
        if 'deemed_export' not in orders.mapped('sale_type') or any(order.state != 'sale' for order in orders):
            raise UserError(self.env._("Only confirmed deemed export orders send their documents."))
        if missing := self._export_missing_documents():
            raise UserError(self.env._("Before sending the documents:\n- %s", '\n- '.join(missing)))
        parts = self._export_document_parts()
        pdf = self._merge_document_parts(parts)
        name = self.env._("Documents %(lc)s.pdf", lc=(self.lc_number or ' '.join(orders.mapped('name'))).replace('/', '-'))
        self.export_documents_id = self.env['ir.attachment'].create({
            'name': name, 'raw': pdf, 'mimetype': 'application/pdf', 'res_model': self._name, 'res_id': self.id})
        sent = self.export_documents_id.copy({'res_model': 'mail.compose.message', 'res_id': 0})
        ctx = {
            'default_model': self._name,
            'default_res_ids': self.ids,
            'default_composition_mode': 'comment',
            'default_email_layout_xmlid': 'mail.mail_notification_layout_with_responsible_signature',
            'mark_export_documents_sent': True,
        }
        composer = self.env['mail.compose.message'].with_context(ctx).create({
            'model': self._name,
            'res_ids': str(self.ids),
            'composition_mode': 'comment',
            'message_type': 'comment',
            'subject': self.env._("Delivery documents: %(ref)s - %(company)s",
                                  ref=self.lc_number or self._order_references(), company=self.company_id.name),
            'body': self._export_mail_body([name for name, __ in parts]),
            'partner_ids': [Command.set(orders.partner_id.ids)],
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

    def _order_references(self):
        """The buyer's own references of the orders, else their numbers"""
        return ', '.join(order.client_order_ref or order.name for order in self._active_orders())

    def _export_mail_body(self, names):
        lc = self.env._(" against back-to-back LC %(lc)s dated %(date)s", lc=self.lc_number,
                        date=format_date(self.env, self.lc_date)) if self.lc_number and self.lc_date else ''
        orders = self._active_orders()
        return Markup('<p>%s</p><p>%s</p><ul>%s</ul><p>%s</p>') % (
            self.env._("Dear %s,", orders[:1].partner_id.name),
            self.env._("The goods of your order %(ref)s%(lc)s are delivered. Please find attached, in one PDF:",
                       ref=self._order_references(), lc=lc),
            Markup('').join(Markup('<li>%s</li>') % name for name in names),
            self.env._("Kindly check the delivered quantities and accept the documents, or let us know "
                       "what to amend."))

    def message_post(self, **kwargs):
        if self.env.context.get('mark_export_documents_sent'):
            sent = self.filtered(lambda lc: lc.export_status in ('ready', 'amendment', 'sent'))
            sent.write({'export_stage': 'sent', 'export_sent_date': fields.Date.context_today(self)})
            for lc in sent.with_context(mark_export_documents_sent=False):
                lc._log_sent_on_orders()
        return super().message_post(**kwargs)

    def _log_sent_on_orders(self):
        """On each order: a note, with the PDF sent (so in the order's Documents folder)"""
        self.ensure_one()
        document = self.export_documents_id
        for order in self._active_orders():
            order.message_post(
                body=self.env._("Documents of LC %s sent to the buyer, once for all its orders.", self.display_name),
                attachments=[(document.name, bytes(document.raw))] if document else [],
                message_type='comment', subtype_xmlid='mail.mt_note')

    # ---- the buyer's answer ----------------------------------------------------------------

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
            'context': {'default_lc_id': self.id, 'default_mode': mode},
        }

    def action_export_accepted(self):
        return self._export_stage_wizard('accepted', self.env._("Buyer Accepted"))

    def action_export_amendment(self):
        return self._export_stage_wizard('amendment', self.env._("Amendment Requested"))

    def action_view_shortage_credit_notes(self):
        self.ensure_one()
        action = self._records_action(self.env._("Shortage Credit Notes"), self.shortage_credit_note_ids)
        action['context'] = {'create': False, 'default_move_type': 'out_refund'}
        return action
