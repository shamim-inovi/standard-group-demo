import logging

from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class PurchaseOrder(models.Model):
    _name = 'purchase.order'
    _inherit = ['purchase.order', 'procurement.approval.mixin']

    _approval_scope = 'po'
    _approval_activity_xmlid = 'standardmh_import_lc.mail_activity_type_po_approval'

    # ---- PO approval ----------------------------------------------------------------------------
    po_approval_enabled = fields.Boolean(related='company_id.po_approval_enabled', string='PO Approval On')
    po_approval_state = fields.Selection([
        ('to_approve', 'Waiting for Approval'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ], string='PO Approval', copy=False, readonly=True, tracking=True)
    approval_ids = fields.One2many('procurement.approval.line', 'order_id', string='Approvals', copy=False,
                                   readonly=True)

    # ---- supplier PI and import LC --------------------------------------------------------------
    supplier_pi_ids = fields.One2many('purchase.supplier.pi', 'order_id', string='Supplier PIs', copy=False)
    supplier_pi_count = fields.Integer(compute='_compute_supplier_pi')
    supplier_pi_id = fields.Many2one('purchase.supplier.pi', string='Latest Supplier PI',
                                     compute='_compute_supplier_pi')
    supplier_pi_state = fields.Selection(
        [('submitted', 'Submitted'), ('accepted', 'Accepted'), ('amendment_requested', 'Amendment Requested'),
         ('superseded', 'Superseded')], string='Supplier PI Status', compute='_compute_supplier_pi')
    pi_accepted = fields.Boolean(string='PI Accepted', compute='_compute_supplier_pi')
    import_lc_ids = fields.One2many('purchase.import.lc', 'order_id', string='Import LCs', copy=False)
    # the order printed by Odoo, for its import LC's documents when the vendor uploaded no quotation PDF
    lc_quotation_print_id = fields.Many2one('ir.attachment', string='Printed Quotation', copy=False, readonly=True)
    import_lc_count = fields.Integer(compute='_compute_import_lc')
    import_lc_id = fields.Many2one('purchase.import.lc', string='Import LC', compute='_compute_import_lc')
    can_create_import_lc = fields.Boolean(compute='_compute_import_lc')
    # the badge at the top right of the form: where the order stands after its confirmation (the
    # supplier's PI, then the import LC's stage)
    import_status_badge = fields.Char(string='Import Status', compute='_compute_import_status_badge')
    import_status_tone = fields.Selection(
        [('muted', 'Muted'), ('info', 'Info'), ('warning', 'Warning'), ('success', 'Success'),
         ('danger', 'Danger')], compute='_compute_import_status_badge')
    # the import LC's payments (margin, at sight, at maturity), linked to the order when made
    lc_payment_ids = fields.One2many('account.payment', 'purchase_order_id', string='LC Payments', readonly=True)
    lc_payment_count = fields.Integer(compute='_compute_lc_paid')
    lc_paid_amount = fields.Monetary(string='LC Paid', compute='_compute_lc_paid', currency_field='currency_id')
    lc_paid_percent = fields.Float(string='LC Paid (%)', compute='_compute_lc_paid')

    @api.depends('supplier_pi_ids.state', 'supplier_pi_ids.version')
    def _compute_supplier_pi(self):
        for order in self:
            pis = order.sudo().supplier_pi_ids
            latest = pis.sorted('version', reverse=True)[:1]
            order.supplier_pi_count = len(pis)
            order.supplier_pi_id = latest
            order.supplier_pi_state = latest.state
            order.pi_accepted = latest.state == 'accepted'

    @api.depends('import_lc_ids.state', 'supplier_pi_ids.state', 'state')
    def _compute_import_lc(self):
        for order in self:
            lcs = order.sudo().import_lc_ids
            active = lcs.filtered(lambda lc: lc.state != 'cancelled')
            order.import_lc_count = len(lcs)
            order.import_lc_id = active[:1] or lcs[:1]
            order.can_create_import_lc = order.state == 'purchase' and order.pi_accepted and not active

    @api.depends_context('uid')
    @api.depends('state', 'po_approval_state', 'approval_ids.state', 'lc_type', 'supplier_pi_ids.state',
                 'supplier_pi_ids.version', 'import_lc_ids.state', 'import_lc_ids.approval_ids.state')
    def _compute_import_status_badge(self):
        _ = self.env._
        for order in self:
            text, tone = False, False
            lc = order.sudo().import_lc_ids.filtered(lambda l: l.state != 'cancelled')[:1]
            pi = order.supplier_pi_id
            if order.state == 'to approve' and order.po_approval_state == 'to_approve':
                approver = order.current_approver_id
                text = _("Waiting for PO approval: %s", approver.name) if approver \
                    else _("Waiting for PO approval")
                tone = 'warning'
            elif order.state not in ('purchase', 'done'):
                pass
            elif lc:
                lc = lc.with_env(self.env)
                text, tone = _("LC %(lc)s: %(status)s", lc=lc.name, status=lc.sudo().status_badge), \
                    lc.sudo().status_badge_tone
            elif pi.state == 'submitted':
                text = _("Supplier PI %(number)s (v%(version)s): waiting for your review", number=pi.pi_number,
                         version=pi.version)
                tone = 'warning'
            elif pi.state == 'amendment_requested':
                text = _("PI amendment requested: waiting for the supplier's new PI")
                tone = 'info'
            elif pi.state == 'accepted':
                text = _("PI %s accepted: create the import LC", pi.pi_number) if order.lc_type \
                    else _("PI %s accepted", pi.pi_number)
                tone = 'info' if order.lc_type else 'success'
            elif order.lc_type:
                text, tone = _("Waiting for the supplier's Proforma Invoice"), 'muted'
            order.import_status_badge = text
            order.import_status_tone = tone

    @api.depends('lc_payment_ids.state', 'import_lc_ids.state', 'import_lc_ids.amount')
    def _compute_lc_paid(self):
        for order in self:
            lc = order.sudo().import_lc_id.filtered(lambda l: l.state != 'cancelled')
            order.lc_payment_count = len(order.sudo().lc_payment_ids)
            if lc:
                paid = lc.paid_amount
                if lc.currency_id != order.currency_id:
                    paid = lc.currency_id._convert(paid, order.currency_id, order.company_id,
                                                   fields.Date.context_today(order))
                order.lc_paid_amount = paid
                order.lc_paid_percent = lc.paid_percent
            else:
                order.lc_paid_amount = 0.0
                order.lc_paid_percent = 0.0

    # ---- confirmation with the approval ---------------------------------------------------------

    def _lc_quotation_attachment(self):
        """The order's quotation for its import LC: the vendor's latest uploaded quotation PDF, else
        the order printed once by Odoo (the accepted lines, prices and terms). Nothing when it
        cannot be printed (noted in the log)."""
        self.ensure_one()
        order = self.sudo()
        pdfs = order.vb_quotation_pdf_ids.sorted('id')
        if pdfs:
            return pdfs[-1]
        if not order.lc_quotation_print_id:
            try:
                pdf = self.env['ir.actions.report'].sudo()._render_qweb_pdf(
                    'purchase.action_report_purchase_order', order.ids)[0]
            except Exception:  # noqa: BLE001 - no wkhtmltopdf, a broken report: the LC goes without it
                _logger.exception("The quotation of %s could not be printed for its import LC", order.name)
                return self.env['ir.attachment']
            order.lc_quotation_print_id = self.env['ir.attachment'].sudo().create({
                'name': f"{order.name} - quotation (printed by Odoo).pdf",
                'raw': pdf, 'mimetype': 'application/pdf',
                'res_model': order._name, 'res_id': order.id,
                'description': "The vendor uploaded no quotation PDF: the accepted order as printed by Odoo",
            })
        return order.lc_quotation_print_id

    def _po_approval_required(self):
        self.ensure_one()
        return self.company_id.po_approval_enabled and self.po_approval_state != 'approved'

    def button_confirm(self):
        """With PO approval on, an RFQ goes for approval instead of being confirmed (also from
        the requisition's Accept, which confirms through here); the last step confirms it"""
        waiting = self.browse()
        for order in self.filtered(lambda o: o.state in ('draft', 'sent') and o._po_approval_required()):
            error = order._confirmation_error_message()
            if error:
                raise UserError(error)
            if order._start_approval():
                order.write({'state': 'to approve', 'po_approval_state': 'to_approve'})
                waiting |= order
            else:
                order.message_post(body=self.env._(
                    "PO approval is on, but no PO Approval Step is configured: confirmed without approval."))
        # PO approval off, though steps are configured: said on the order (no approval asked)
        unapproved = (self - waiting).filtered(lambda o: o.state in ('draft', 'sent') and not o.company_id.po_approval_enabled)
        if unapproved and self.env['procurement.approval.step']._steps('po', unapproved[0].company_id):
            for order in unapproved:
                order.message_post(body=self.env._(
                    "PO approval is off (Settings > Procurement > PO approval): confirmed without the PO "
                    "Approval Steps."))
        return super(PurchaseOrder, self - waiting).button_confirm()

    def action_send_for_approval(self):
        self.ensure_one()
        if not self.company_id.po_approval_enabled:
            raise UserError(self.env._("PO approval is off (Settings > Procurement)."))
        if self.state not in ('draft', 'sent'):
            raise UserError(self.env._("Only an RFQ goes for approval."))
        return self.button_confirm()

    def _approval_allowed(self):
        # the approval steps approved it: whoever approved last confirms it
        if self.po_approval_state == 'approved':
            return True
        return super()._approval_allowed()

    def button_approve(self, force=False):
        pending = self.filtered(lambda o: o.company_id.po_approval_enabled and o.po_approval_state == 'to_approve')
        if pending:
            raise UserError(self.env._("%s waits for its approval steps: the last approval confirms it.",
                                       ', '.join(pending.mapped('name'))))
        return super().button_approve(force=force)

    def action_rfq_send(self):
        if self.company_id.po_approval_enabled and self.po_approval_state == 'to_approve':
            raise UserError(self.env._("%s waits for approval: it is sent to the supplier once approved.", self.name))
        return super().action_rfq_send()

    def button_draft(self):
        self.filtered(lambda o: o.po_approval_state == 'to_approve')._cancel_approval(self.env._("Set to draft"))
        self.filtered('po_approval_state').po_approval_state = False
        return super().button_draft()

    def button_cancel(self):
        self.filtered(lambda o: o.po_approval_state == 'to_approve')._cancel_approval(self.env._("Cancelled"))
        return super().button_cancel()

    def _approval_template_xmlid(self):
        return 'standardmh_import_lc.mail_template_po_approval_request'

    def _approval_done(self):
        self.ensure_one()
        self.po_approval_state = 'approved'
        self.with_context(skip_alternative_check=True, bond_limit_no_wizard=True).button_approve()

    def _approval_rejected(self, reason):
        self.ensure_one()
        self.write({'po_approval_state': 'rejected', 'state': 'draft'})
        template = self.env.ref('standardmh_import_lc.mail_template_po_rejected', raise_if_not_found=False)
        self._send_template(template, (self.user_id | self.create_uid).partner_id,
                            ctx={'reject_reason': reason})

    # ---- smart buttons --------------------------------------------------------------------------

    def action_view_supplier_pi(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('standardmh_import_lc.action_supplier_pi')
        action['domain'] = [('order_id', '=', self.id)]
        action['context'] = {'default_order_id': self.id}
        if self.supplier_pi_id:
            action.update({'view_mode': 'form', 'views': [(False, 'form')], 'res_id': self.supplier_pi_id.id})
        return action

    def action_view_import_lc(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('standardmh_import_lc.action_import_lc')
        action['domain'] = [('order_id', '=', self.id)]
        action['context'] = {'default_order_id': self.id}
        if self.import_lc_id:
            action.update({'view_mode': 'form', 'views': [(False, 'form')], 'res_id': self.import_lc_id.id})
        return action

    def action_view_lc_payments(self):
        self.ensure_one()
        payments = self.sudo().lc_payment_ids
        action = {'type': 'ir.actions.act_window', 'name': self.env._("LC Payments of %s", self.name),
                  'res_model': 'account.payment', 'view_mode': 'list,form',
                  'domain': [('id', 'in', payments.ids)], 'context': {'create': False}}
        if len(payments) == 1:
            action.update({'view_mode': 'form', 'views': [(False, 'form')], 'res_id': payments.id})
        return action

    def action_create_import_lc(self):
        self.ensure_one()
        lc = self.env['purchase.import.lc'].create({'order_id': self.id})
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'purchase.import.lc',
            'view_mode': 'form',
            'res_id': lc.id,
            'target': 'current',
        }

    # ---- bills: due at the LC's maturity ---------------------------------------------------------

    def _lc_maturity_date(self):
        self.ensure_one()
        lc = self.sudo().import_lc_ids.filtered(lambda l: l.state in ('accepted', 'paid'))[:1]
        return lc.maturity_date

    def _prepare_invoice(self):
        values = super()._prepare_invoice()
        maturity = self._lc_maturity_date()
        if maturity:
            values.update({'invoice_payment_term_id': False, 'invoice_date_due': maturity})
        return values
