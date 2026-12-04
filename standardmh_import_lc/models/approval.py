from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError

from odoo.addons.VendorBid.utils.mail_utils import get_smtp_server_email

APPROVAL_SCOPES = [('po', 'Purchase Order'), ('lc', 'Import LC')]


class ProcurementApprovalStep(models.Model):
    """A configured approval step (like VendorBid's CS Approval Steps): who approves, in which
    order. One model for the PO and the import LC steps, told apart by their scope."""
    _name = 'procurement.approval.step'
    _description = 'Procurement Approval Step'
    _order = 'sequence, id'

    scope = fields.Selection(APPROVAL_SCOPES, required=True, index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Step', required=True, help="What the approver does, e.g. Checked by (Finance)")
    user_id = fields.Many2one('res.users', string='Approver', required=True, domain="[('share', '=', False)]")
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    active = fields.Boolean(default=True)

    @api.model
    def _steps(self, scope, company):
        return self.sudo().search([('scope', '=', scope), ('company_id', 'in', (False, company.id))])


class ProcurementApprovalLine(models.Model):
    """A step of one record's approval (a PO or an import LC): who, when, approved or rejected
    (why). Like VendorBid's supplies.cs.approval."""
    _name = 'procurement.approval.line'
    _description = 'Procurement Approval'
    _order = 'sequence, id'

    order_id = fields.Many2one('purchase.order', index=True, ondelete='cascade')
    lc_id = fields.Many2one('purchase.import.lc', index=True, ondelete='cascade')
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


class ProcurementMailMixin(models.AbstractModel):
    """The emails of the PO, the supplier PI and the import LC: a template queued to partners,
    noted in the chatter"""
    _name = 'procurement.mail.mixin'
    _description = 'Procurement Emails'

    def _send_template(self, template, partners, ctx=None, attachments=None):
        """Email a template of this record to these partners (queued), noted in the chatter"""
        self.ensure_one()
        partners = partners.filtered('email')
        if not template or not partners:
            return
        values = {
            'email_from': get_smtp_server_email(self.env),
            'recipient_ids': [fields.Command.link(p.id) for p in partners],
        }
        if attachments:
            values['attachment_ids'] = [fields.Command.link(a.id) for a in attachments]
        template.sudo().with_context(**(ctx or {})).send_mail(self.id, email_values=values)
        self.sudo().message_post(body=Markup(self.env._("Email <b>%(subject)s</b> sent to %(to)s.")) % {
            'subject': template.name, 'to': ', '.join(partners.mapped('name'))})

    def _procurement_recipients(self, order):
        """The PO's buyer and the Procurement Managers"""
        group = self.env.ref('VendorBid.group_supplies_approver')
        users = order.user_id | self.env['res.users'].sudo().search(
            [('all_group_ids', 'in', group.id), ('share', '=', False), ('company_ids', 'in', order.company_id.id)])
        return users.partner_id


class ProcurementApprovalMixin(models.AbstractModel):
    """The approval of a record by the configured steps of its scope, in sequence: an activity
    for each step's approver, Approve / Reject (with a comment) by that approver only. The model
    defines `approval_ids` (procurement.approval.line) and the hooks `_approval_done` and
    `_approval_rejected`."""
    _name = 'procurement.approval.mixin'
    _inherit = ['procurement.mail.mixin']
    _description = 'Procurement Approval'

    _approval_scope = None
    _approval_activity_xmlid = None

    current_approval_id = fields.Many2one('procurement.approval.line', compute='_compute_current_approval')
    current_approver_id = fields.Many2one('res.users', string='Waiting For', compute='_compute_current_approval')
    can_approve = fields.Boolean(compute='_compute_current_approval')

    @api.depends_context('uid')
    @api.depends('approval_ids.state')
    def _compute_current_approval(self):
        for record in self:
            step = record.approval_ids.filtered(lambda a: a.state == 'pending')[:1]
            record.current_approval_id = step
            record.current_approver_id = step.user_id
            record.can_approve = bool(step) and step.user_id == self.env.user

    def _approval_link_field(self):
        return 'order_id' if self._name == 'purchase.order' else 'lc_id'

    def _approval_template_xmlid(self):
        """The email to the approver of a step (optional)"""
        return False

    def _start_approval(self):
        """Lines from the configured steps (earlier ones cancelled), the first step's activity.
        Returns False when no step is configured."""
        self.ensure_one()
        steps = self.env['procurement.approval.step']._steps(self._approval_scope, self.company_id)
        if not steps:
            return False
        record = self.sudo()
        record.approval_ids.filtered(lambda a: a.state in ('waiting', 'pending')).state = 'cancelled'
        link = self._approval_link_field()
        self.env['procurement.approval.line'].sudo().create([{
            link: self.id, 'sequence': step.sequence, 'name': step.name, 'user_id': step.user_id.id,
        } for step in steps])
        record.message_post(body=self.env._("Sent for approval by %(user)s: %(steps)s.", user=self.env.user.name,
                                            steps=', '.join(f"{s.name} ({s.user_id.name})" for s in steps)))
        record._next_approval()
        return True

    def _active_approvals(self):
        return self.approval_ids.filtered(lambda a: a.state != 'cancelled')

    def _next_approval(self):
        """The next step waits for its approver (an activity and an email), or all approved"""
        self.ensure_one()
        step = self.approval_ids.filtered(lambda a: a.state == 'waiting').sorted(lambda a: (a.sequence, a.id))[:1]
        if not step:
            self.message_post(body=self.env._("Approved by every step."))
            self._approval_done()
            return
        step.state = 'pending'
        self.activity_schedule(
            self._approval_activity_xmlid, user_id=step.user_id.id,
            note=self.env._("%(step)s: approve or reject %(name)s.", step=step.name, name=self.display_name))
        template = self._approval_template_xmlid() and self.env.ref(self._approval_template_xmlid(),
                                                                    raise_if_not_found=False)
        if template and step.user_id.partner_id.email:
            self._send_template(template, step.user_id.partner_id, ctx={'approval_step': step.name})

    def _check_approver(self):
        self.ensure_one()
        step = self.current_approval_id
        if not step:
            raise UserError(self.env._("%s is not waiting for approval.", self.display_name))
        if step.user_id != self.env.user:
            raise UserError(self.env._("%(name)s waits for %(user)s (%(step)s).", name=self.display_name,
                                       user=step.user_id.name, step=step.name))

    def _done_approval_activities(self, feedback):
        activity_type = self.env.ref(self._approval_activity_xmlid, raise_if_not_found=False)
        for record in self:
            activities = record.sudo().activity_ids.filtered(lambda a: a.activity_type_id == activity_type)
            if activities:
                activities.action_feedback(feedback=feedback)

    def action_approve(self):
        for record in self:
            record._check_approver()
            step = record.current_approval_id
            step.sudo().write({'state': 'approved', 'date': fields.Datetime.now()})
            record = record.sudo()
            record._done_approval_activities(self.env._("%s: approved", step.name))
            record.message_post(body=self.env._("%(step)s: approved by %(user)s.", step=step.name,
                                                user=self.env.user.name))
            record._next_approval()
        return True

    def action_reject(self):
        self.ensure_one()
        self._check_approver()
        return self.env['procurement.comment.wizard']._open(self, '_reject', self.env._("Reject %s", self.display_name),
                                                             self.env._("Reject"))

    def _reject(self, reason):
        self.ensure_one()
        self._check_approver()
        step = self.current_approval_id
        step.sudo().write({'state': 'rejected', 'date': fields.Datetime.now(), 'comment': reason})
        self.approval_ids.filtered(lambda a: a.state == 'waiting').sudo().state = 'cancelled'
        record = self.sudo()
        record._done_approval_activities(self.env._("%(step)s: rejected (%(reason)s)", step=step.name, reason=reason))
        record.message_post(body=self.env._("%(step)s: rejected by %(user)s: %(reason)s",
                                            step=step.name, user=self.env.user.name, reason=reason))
        record._approval_rejected(reason)

    def _cancel_approval(self, feedback):
        """Stop a running approval (the record went back to draft or was cancelled)"""
        for record in self.sudo():
            record.approval_ids.filtered(lambda a: a.state in ('waiting', 'pending')).state = 'cancelled'
            record._done_approval_activities(feedback)

    def _approval_done(self):
        raise NotImplementedError

    def _approval_rejected(self, reason):
        raise NotImplementedError
