import hashlib

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..utils.mail_utils import get_smtp_server_email


class SuppliesCsApprover(models.Model):
    """A step of the Comparative Statement approval: who approves, in which order (sequence)"""
    _name = 'supplies.cs.approver'
    _description = 'CS Approval Step'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    name = fields.Char(string='Step', required=True, help="What the approver does, e.g. Checked by (Finance)")
    user_id = fields.Many2one('res.users', string='Approver', required=True,
                              domain="[('share', '=', False)]")
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)


class SuppliesCs(models.Model):
    """A Comparative Statement as printed (its PDF and its quotations), one version per print of a
    new selection, approved by the CS approval steps in their order"""
    _name = 'supplies.cs'
    _description = 'Comparative Statement'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'rfp_id, version desc'

    rfp_id = fields.Many2one('supplies.rfp', string='Requisition', required=True, index=True, ondelete='cascade')
    version = fields.Integer(required=True, readonly=True)
    name = fields.Char(compute='_compute_name', store=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    order_ids = fields.Many2many('purchase.order', 'supplies_cs_purchase_order_rel', 'cs_id', 'order_id',
                                 string='Quotations', readonly=True)
    attachment_id = fields.Many2one('ir.attachment', string='PDF', readonly=True)
    state = fields.Selection([
        ('to_approve', 'To Approve'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('superseded', 'Superseded'),
    ], default='to_approve', required=True, readonly=True, tracking=True, index=True)
    approval_ids = fields.One2many('supplies.cs.approval', 'cs_id', string='Approvals', readonly=True)
    current_approval_id = fields.Many2one('supplies.cs.approval', compute='_compute_current_approval')
    current_approver_id = fields.Many2one('res.users', string='Waiting For', related='current_approval_id.user_id')
    can_approve = fields.Boolean(compute='_compute_current_approval')
    lowest_partner_id = fields.Many2one('res.partner', string='Lowest Offer (L1)', readonly=True)
    prepared_signature = fields.Binary(string="Prepared By's Signature", attachment=True, readonly=True, copy=False)
    fingerprint = fields.Char(readonly=True, copy=False,
                              help="What the CS printed (prices, terms, scores, status): printed again unchanged, the same version")
    note = fields.Text(string='Note')

    _version_unique = models.Constraint('UNIQUE(rfp_id, version)', "A requisition has one CS of each version.")

    @api.depends('rfp_id.rfp_number', 'version')
    def _compute_name(self):
        for cs in self:
            cs.name = f"{cs.rfp_id.rfp_number} / CS v{cs.version}"

    @api.depends('approval_ids.state')
    def _compute_current_approval(self):
        for cs in self:
            cs.current_approval_id = cs.approval_ids.filtered(lambda a: a.state == 'pending')[:1]
            cs.can_approve = cs.state == 'to_approve' and cs.current_approval_id.user_id == self.env.user

    # ---- creation ------------------------------------------------------------------------------

    @api.model
    def _for_quotations(self, orders):
        """The CS of these quotations: the requisition's latest one when it printed the same (and
        was not rejected), else a new version"""
        rfp = orders.rfp_id
        latest = self.sudo().search([('rfp_id', '=', rfp.id), ('state', 'in', ('to_approve', 'approved'))],
                                    order='version desc', limit=1)
        if latest and latest.fingerprint == self._fingerprint(orders):
            return latest
        return self._issue(rfp, orders)

    @api.model
    def _fingerprint(self, orders):
        """A hash of what the CS prints: the quotations, their prices, terms, scores and status,
        and the requisition's AI summary"""
        orders = orders.sudo().sorted('id')
        data = [orders.rfp_id.cs_ai_summary or '']
        for order in orders:
            data.append([order.id, order.partner_id.id, order.currency_id.id, order.amount_total, order.incoterm_id.id,
                         order.payment_term_id.id, order.lc_type, order.lc_tenor_days, str(order.date_planned),
                         order.warrenty_period, order.score, order.recommended, order.state,
                         order.vb_lead_time_days, str(order.vb_offer_validity), order.vb_mill or '',
                         order.vb_port_of_loading or ''])
            data.extend([line.product_id.id, line.product_qty, line.price_unit, line.delivery_charge]
                        for line in order.order_line)
        return hashlib.sha256(repr(data).encode()).hexdigest()

    @api.model
    def _issue(self, rfp, orders):
        """Print a new version of the requisition's CS, keep its PDF, start its approval"""
        Cs = self.sudo()
        version = max(Cs.with_context(active_test=False).search([('rfp_id', '=', rfp.id)]).mapped('version') or [0]) + 1
        company = orders.company_id[:1] or self.env.company
        steps = self.env['supplies.cs.approver'].sudo().search([('company_id', 'in', (False, company.id))])
        statement = orders._get_comparative_statement()
        cs = Cs.create({
            'rfp_id': rfp.id,
            'company_id': company.id,
            'version': version,
            'order_ids': [fields.Command.set(orders.ids)],
            'lowest_partner_id': statement['lowest']['order'].partner_id.id if statement['lowest'] else False,
            'fingerprint': self._fingerprint(orders),
            'prepared_signature': self.env.user.sudo().cs_signature,
            'approval_ids': [fields.Command.create({
                'sequence': step.sequence, 'name': step.name, 'user_id': step.user_id.id,
            }) for step in steps],
        })
        # the earlier versions waiting for approval are replaced by this one
        older = Cs.search([('rfp_id', '=', rfp.id), ('state', '=', 'to_approve'), ('id', '!=', cs.id)])
        if older:
            older.approval_ids.filtered(lambda a: a.state in ('pending', 'waiting')).state = 'cancelled'
            older._done_activities(self.env._("Superseded by %s", cs.name))
            older.state = 'superseded'
        cs._render_pdf()
        cs.message_post(body=self.env._(
            "CS printed by %(user)s with %(count)s quotation(s): %(orders)s.",
            user=self.env.user.name, count=len(orders), orders=', '.join(orders.mapped('name'))),
            attachment_ids=cs.attachment_id.ids)
        rfp.sudo().message_post(body=Markup(self.env._("Comparative Statement %(cs)s printed (%(orders)s).")) % {
            'cs': cs._get_html_link(), 'orders': ', '.join(orders.mapped('name'))})
        if cs.approval_ids:
            cs._next_approval()
        else:  # no approval step configured: approved as printed
            cs.state = 'approved'
            cs._notify_approved()
        return cs

    def _render_pdf(self):
        """(Re)print the PDF of this version: when printed, then with each approval's signature"""
        self.ensure_one()
        cs = self.sudo()
        pdf = self.env['ir.actions.report'].sudo().with_context(cs_id=cs.id)._render_qweb_pdf(
            'VendorBid.action_report_comparative_statement', cs.order_ids.ids)[0]
        if cs.attachment_id:
            cs.attachment_id.raw = pdf
        else:
            cs.attachment_id = self.env['ir.attachment'].sudo().create({
                'name': f"Comparative Statement {cs.rfp_id.rfp_number} v{cs.version}.pdf",
                'raw': pdf,
                'mimetype': 'application/pdf',
                'res_model': cs._name,
                'res_id': cs.id,
            })

    # ---- approval ------------------------------------------------------------------------------

    def _next_approval(self):
        """The next step waits for its approver (an activity), or the CS is approved"""
        self.ensure_one()
        step = self.approval_ids.filtered(lambda a: a.state == 'waiting').sorted(lambda a: (a.sequence, a.id))[:1]
        if not step:
            self.state = 'approved'
            self.rfp_id.sudo().message_post(body=Markup(self.env._("Comparative Statement %s approved.")) % self._get_html_link())
            self.message_post(body=self.env._("Approved by every step."))
            self._notify_approved()
            return
        step.state = 'pending'
        # the approver is emailed below (whatever their notification preference): no second email
        # for the activity
        self.with_context(mail_activity_quick_update=True).activity_schedule(
            'VendorBid.mail_activity_type_cs_approval', user_id=step.user_id.id,
            note=self.env._("%(step)s: approve or reject %(cs)s.", step=step.name, cs=self.name))
        self._email_approver(step)

    def _notify_approved(self):
        """The CS approved (every step): the Procurement Managers who decide (not who raised the
        requisition) are emailed to accept one of its quotations, and get a Quotation Acceptance
        activity on the requisition (the recommendation's one brought up to date)"""
        self.ensure_one()
        rfp = self.rfp_id.sudo()
        if rfp.state != 'recommendation':
            return
        managers = rfp._activity_managers()
        orders = ', '.join(self.order_ids.mapped(lambda o: f"{o.name} ({o.partner_id.name})"))
        note = self.env._("%(cs)s is approved: accept one of its quotations (%(orders)s).", cs=self.name, orders=orders)
        type_xmlid = 'VendorBid.mail_activity_type_rfp_acceptance'
        activity_type = self.env.ref(type_xmlid, raise_if_not_found=False)
        if activity_type:
            deadline = activity_type._get_date_deadline()
            existing = rfp.activity_ids.filtered(lambda a: a.activity_type_id == activity_type)
            for manager in managers:
                mine = existing.filtered(lambda a: a.user_id == manager)
                if mine:
                    mine.write({'note': note, 'date_deadline': deadline})
                else:
                    rfp.activity_schedule(type_xmlid, date_deadline=deadline, note=note, user_id=manager.id)
        partners = managers.partner_id.filtered('email')
        template = self.env.ref('VendorBid.mail_template_cs_approved', raise_if_not_found=False)
        if template and partners:
            values = {
                'email_from': get_smtp_server_email(self.env),
                'recipient_ids': [fields.Command.link(p.id) for p in partners],
            }
            if self.attachment_id:
                values['attachment_ids'] = [fields.Command.link(self.attachment_id.id)]
            template.sudo().send_mail(self.id, email_values=values)
            self.sudo().message_post(body=self.env._(
                "Approved: %s emailed to accept a quotation.", ', '.join(partners.mapped('name'))))

    def _email_approver(self, step):
        """The step's approver emailed: the CS to approve, its PDF attached (queued), noted on the CS"""
        self.ensure_one()
        partner = step.user_id.partner_id
        template = self.env.ref('VendorBid.mail_template_cs_approval_request', raise_if_not_found=False)
        if not template or not partner.email:
            self.sudo().message_post(body=self.env._(
                "%(user)s has no email address: not emailed for %(step)s (the activity only).",
                user=step.user_id.name, step=step.name))
            return False
        values = {
            'email_from': get_smtp_server_email(self.env),
            'recipient_ids': [fields.Command.link(partner.id)],
        }
        if self.attachment_id:
            values['attachment_ids'] = [fields.Command.link(self.attachment_id.id)]
        template.sudo().with_context(cs_step_name=step.name, cs_approver_name=step.user_id.name).send_mail(
            self.id, email_values=values)
        self.sudo().message_post(body=self.env._("Approval request emailed to %(user)s (%(step)s).",
                                                 user=step.user_id.name, step=step.name))
        return True

    def _sent_notification(self):
        """What Send CS for Approval shows: sent, and who was emailed (the first step's approver;
        the next ones when their turn comes)"""
        self.ensure_one()
        _ = self.env._
        if self.state == 'approved':
            title, kind = _("%s approved", self.name), 'success'
            message = _("No CS approval step is configured: the CS is approved as sent.")
        else:
            step = self.current_approval_id
            waiting = self.approval_ids.filtered(lambda a: a.state == 'waiting').sorted(lambda a: (a.sequence, a.id))
            emailed = step.user_id.partner_id.email
            title, kind = _("%s sent for approval", self.name), 'success'
            message = _("%(user)s (%(step)s) was emailed the CS to approve.", user=step.user_id.name, step=step.name) \
                if emailed else _("%(user)s (%(step)s) has no email address: they see it in their activities.",
                                  user=step.user_id.name, step=step.name)
            if waiting:
                message += ' ' + _("Then, in turn: %s, each emailed when their step comes.",
                                   ', '.join(f"{a.user_id.name} ({a.name})" for a in waiting))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': title, 'message': message, 'type': kind, 'sticky': False,
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }

    def _check_approver(self):
        self.ensure_one()
        if self.state != 'to_approve':
            raise UserError(self.env._("%s is not waiting for approval.", self.name))
        if self.current_approval_id.user_id != self.env.user:
            raise UserError(self.env._("%(cs)s waits for %(user)s (%(step)s).", cs=self.name,
                                       user=self.current_approval_id.user_id.name, step=self.current_approval_id.name))

    def _done_activities(self, feedback):
        activity_type = self.env.ref('VendorBid.mail_activity_type_cs_approval', raise_if_not_found=False)
        for cs in self:
            activities = cs.sudo().activity_ids.filtered(lambda a: a.activity_type_id == activity_type)
            if activities:
                activities.action_feedback(feedback=feedback)

    def action_approve(self):
        for cs in self:
            cs._check_approver()
            step = cs.current_approval_id
            step.sudo().write({'state': 'approved', 'date': fields.Datetime.now(),
                               'signature': self.env.user.sudo().cs_signature})
            cs.sudo()._done_activities(self.env._("%s: approved", step.name))
            cs.sudo().message_post(body=self.env._("%(step)s: approved by %(user)s.", step=step.name, user=self.env.user.name))
            cs.sudo()._next_approval()
            cs._render_pdf()  # with the approver's signature
        return True

    def action_reject(self):
        self.ensure_one()
        self._check_approver()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Reject %s", self.name),
            'res_model': 'supplies.cs.reject.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_cs_id': self.id},
        }

    def _reject(self, reason):
        self.ensure_one()
        self._check_approver()
        step = self.current_approval_id
        step.sudo().write({'state': 'rejected', 'date': fields.Datetime.now(), 'comment': reason})
        self.approval_ids.filtered(lambda a: a.state == 'waiting').sudo().state = 'cancelled'
        cs = self.sudo()
        cs._done_activities(self.env._("%(step)s: rejected (%(reason)s)", step=step.name, reason=reason))
        cs.state = 'rejected'
        cs.message_post(body=self.env._("%(step)s: rejected by %(user)s: %(reason)s",
                                        step=step.name, user=self.env.user.name, reason=reason))
        cs.rfp_id.message_post(body=Markup(self.env._("Comparative Statement %(cs)s rejected by %(user)s: %(reason)s")) % {
            'cs': cs._get_html_link(), 'user': self.env.user.name, 'reason': reason})
        cs._reopen_recommendation(reason)

    def _reopen_recommendation(self, reason):
        """A rejected CS: the requisition back to Closed, its recommendation undone, so that the
        officer recommends again (then prints a new CS for approval)"""
        self.ensure_one()
        rfp = self.rfp_id.sudo()
        if rfp.state != 'recommendation':
            return
        rfp.rfq_ids.filtered('recommended').write({'recommended': False})
        rfp.write({'state': 'closed'})
        rfp.message_post(body=self.env._("Back to Closed: recommend the quotations again, then send a new "
                                         "Comparative Statement for approval."))
        officer = self.create_uid  # who printed it (the officer)
        if officer and not officer.share:
            rfp.activity_schedule(
                'mail.mail_activity_data_todo', user_id=officer.id,
                summary=self.env._("Recommend again"),
                note=self.env._("%(cs)s was rejected: %(reason)s. Recommend the quotations again and print a new CS.",
                                cs=self.name, reason=reason))

    def action_download(self):
        self.ensure_one()
        if not self.attachment_id:
            raise UserError(self.env._("%s has no PDF.", self.name))
        return {'type': 'ir.actions.act_url', 'url': f'/web/content/{self.attachment_id.id}?download=true',
                'target': 'self'}

    def action_view_quotations(self):
        self.ensure_one()
        action = self.rfp_id.action_view_all_rfq()
        action['domain'] = [('id', 'in', self.order_ids.ids)]
        action['name'] = self.env._("Quotations of %s", self.name)
        return action


class SuppliesCsApproval(models.Model):
    """A step of a CS's approval: who, when, approved or rejected (why)"""
    _name = 'supplies.cs.approval'
    _description = 'CS Approval'
    _order = 'sequence, id'

    cs_id = fields.Many2one('supplies.cs', required=True, index=True, ondelete='cascade')
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Step', required=True)
    user_id = fields.Many2one('res.users', string='Approver', required=True)
    state = fields.Selection([
        ('waiting', 'Waiting'),
        ('pending', 'To Approve'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('cancelled', 'Cancelled'),
    ], default='waiting', required=True)
    date = fields.Datetime(string='Date')
    comment = fields.Text(string='Comment')
    signature = fields.Binary(attachment=True, readonly=True, copy=False,
                              help="The approver's signature when they approved (printed on the CS)")
