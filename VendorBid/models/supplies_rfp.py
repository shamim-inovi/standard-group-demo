from odoo import models, fields, api
from odoo.exceptions import UserError
from ..utils.rfp_utils import rfp_state_flow
from ..utils.mail_utils import get_smtp_server_email, get_approver_emails, get_supplier_users


class SuppliesRfp(models.Model):
    """
    Model: supplies.rfp (Request for Purchase)

    This model handles the lifecycle of a Request for Purchase (RFP) from creation to approval and final closure.
    It integrates with reviewers and suppliers, manages email notifications for different state transitions,
    and links with RFQs (Request for Quotations) and Purchase Orders.

    Key Features:
    - Tracks RFP states (Draft, Submitted, Rejected, Approved, Closed, Recommendation, Accepted).
    - Automatically generates unique RFP numbers using a sequence.
    - Allows adding multiple product lines and calculates total amount.
    - Sends email notifications to reviewers and suppliers during state transitions.
    - Supports user permission-based visibility (e.g., reviewer and requester access).
    - Provides actions to view RFQs and Purchase Orders related to the RFP.
    - Ensures only recommended RFQs can proceed to the recommendation stage.
    - Custom visibility logic using computed and searchable fields.
    - Integrates with external utilities: rfp_state_flow decorator, mail utilities.

    Linked Models:
    - `supplies.rfp.product.line`: Product lines added to the RFP.
    - `purchase.order`: RFQs linked to this RFP.
    - `res.partner`: Approved supplier.
    - `res.users`: Reviewers and submitters.

    Security Groups:
    - `group_supplies_requester`: Users who can submit RFPs.
    - `group_supplies_approver`: Users who can approve or reject RFPs.
    """

    _name = 'supplies.rfp'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _description = 'Purchase Requisition'
    _rec_name = 'rfp_number'

    state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('rejected', 'Rejected'),
        ('approved', 'Approved'),
        ('closed', 'Closed'),
        ('reopened', 'Reopened'),  # closed, then open for quotations again (as Approved)
        ('recommendation', 'Recommendation'),
        ('accepted', 'Accepted'),
    ], string='Status', readonly=True, copy=False, index=True, tracking=True, default='draft')
    rfp_number = fields.Char(string='Requisition Number', readonly=True, index=True, copy=False, default='New')
    required_date = fields.Date(string='Required Date', tracking=True,
                                default=lambda self: fields.Date.add(fields.Date.today(), days=7))
    # the Incoterm we would like; each vendor gives its own on the quotation (the PO's Incoterm)
    incoterm_id = fields.Many2one('account.incoterms', string='Preferred Incoterm', tracking=True)
    approved_supplier_id = fields.Many2one('res.partner', string='Approved Supplier')
    product_line_ids = fields.One2many('supplies.rfp.product.line', 'rfp_id', string='Product Lines')
    # all the quotations of the requisition (the "Recommended" column tells which to look at), but
    # not a vendor's draft on the portal: only once the vendor sent it
    rfq_ids = fields.One2many('purchase.order', 'rfp_id', string='Quotations',
                              domain=[('vb_vendor_confirmed', '=', True)])
    num_rfq = fields.Integer(string='Number of Quotations', compute='_compute_num_rfq', store=True)
    total_amount = fields.Monetary(string='Total (tax excl.)', compute='_compute_total_amount', store=True)
    accept_justification = fields.Text(string='Why not the lowest offer', readonly=True, copy=False,
                                       help="Given by the manager who accepted a quotation other than the lowest (L1)")
    currency_id = fields.Many2one('res.currency', string='Currency', default=lambda self: self.env.company.currency_id)
    date_approve = fields.Date(string='Reviewed On', readonly=True)  # when an approver either approves or rejects
    review_by = fields.Many2one('res.users', string='Review By',
                                readonly=True)  # an approver either approves or rejects
    date_accept = fields.Date(string='Accepted On', readonly=True)
    product_category_id = fields.Many2one('product.category', string="Product Category", store=True)
    total_rfq = fields.Integer(string='Total Quotations', compute='_compute_total_rfq', store=False)
    visible_to_reviewer = fields.Boolean(compute='_compute_visible_to_reviewer', search='_search_visible_to_reviewer')
    submitted_by = fields.Many2one('res.users', string='Submitted By', readonly=True)
    # the Comparative Statement's AI summary (Odoo AI), generated on demand, editable, printed on the CS
    cs_ids = fields.One2many('supplies.cs', 'rfp_id', string='Comparative Statements')
    # the latest Comparative Statement sent for approval (a badge on the form, under the number)
    vb_cs_last_id = fields.Many2one('supplies.cs', string='Latest CS', compute='_compute_vb_cs_status')
    vb_cs_status = fields.Selection([
        ('to_approve', 'CS awaiting approval'),
        ('approved', 'CS approved'),
        ('rejected', 'CS rejected'),
    ], string='CS Status', compute='_compute_vb_cs_status')
    vb_cs_waiting_for = fields.Many2one('res.users', string='Waiting For', compute='_compute_vb_cs_status')
    cs_count = fields.Integer(compute='_compute_cs_count', string='CS')
    vb_recommended_count = fields.Integer(compute='_compute_vb_recommended_count', string='Recommended')
    cs_ai_summary = fields.Html(string='AI Summary', copy=False, sanitize=True)
    cs_ai_summary_date = fields.Datetime(string='AI Summary Generated On', readonly=True, copy=False)

    def _compute_visible_to_reviewer(self):
        for rec in self:
            rec.visible_to_reviewer = self._is_visible_to_reviewer(rec)

    def _is_visible_to_reviewer(self, record):
        """
        Determines if a record (RFP) is visible to the current user (reviewer) based on specific conditions.

        Conditions:
        - If the record was created by the current user, it is visible to the user.
        - If the record was created by a user in the 'requester' group and is in 'draft' state, it is visible to the user.
        - If the record was submitted by the current user, it is visible to the user.

        Args:
            record (recordset): The RFP record being checked for visibility.

        Returns:
            bool: True if the record is visible to the current user, False otherwise.
        """
        requester_group = self.env.ref('VendorBid.group_supplies_requester')
        user = self.env.user

        # Check if the record was created by the current user
        if record.create_uid == user:
            return True

        # Check if the record was created by a user in the requester group and is in draft state or was submitted by the user
        if record.create_uid.has_group('VendorBid.group_supplies_requester'):
            if record.state == 'draft' or record.submitted_by == user:
                return True

        return False

    @api.model
    def _search_visible_to_reviewer(self, operator, value):
        """
        Returns the domain for searching records based on visibility to the current user (reviewer).

        This method is used to build the search domain for filtering RFPs that are visible to the current user
        based on the following conditions:
        - The current user is the creator of the RFP.
        - The current user is part of the 'requester' group and the RFP is in 'draft' state or was submitted by the user.

        Args:
            operator (str): The operator used in the search (either '=' or '!=').
            value (bool): The value indicating whether to include or exclude records that are visible to the current user.

        Returns:
            list: A domain to be used in the search query. If `value` is `True`, it returns the domain for visible records;
                  if `value` is `False`, it returns the inverse domain for non-visible records.

        Raises:
            UserError: If the operator is not '=' or '!=' or if the `value` is not a boolean.
        """
        # Ensure the operator is either '=' or '!=' and the value is a boolean
        if operator not in ['=', '!='] or not isinstance(value, bool):
            raise UserError("Unsupported search operation for visible_to_reviewer")

        requester_group = self.env.ref('VendorBid.group_supplies_requester')
        user = self.env.user

        # Construct the domain for the search query based on visibility conditions
        domain = ['|',
                  ('create_uid', '=', user.id),  # Record created by the current user
                  '&',
                  ('create_uid.all_group_ids', 'in', requester_group.id),
                  # Record created by someone in the requester group
                  '|',
                  ('state', '=', 'draft'),  # Record is in 'draft' state
                  ('submitted_by', '=', user.id)  # Record was submitted by the current user
                  ]

        # Return the domain depending on the value of the operator
        return domain if value else ['!', domain]

    def _compute_total_rfq(self):
        """
        Computes the total number of RFQs associated with the current RFP.
        This updates the 'total_rfq' field with the count of related RFQs.

        Args:
            self: The current instance of the RFP record.
        """
        for rec in self:
            rec.total_rfq = len(rec.rfq_ids)

    def action_view_all_rfq(self):
        """
        The requisition's quotations, side by side to compare: the officer scores them (inline)
        and recommends the best (select, then Recommend); the manager accepts one (select, then
        Accept). Recommended quotations show in green.
        """
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': f'Quotations for {self.rfp_number}',
            'res_model': 'purchase.order',
            'view_mode': 'list,form',
            'views': [(self.env.ref('VendorBid.view_requisition_quotation_list').id, 'list'), (False, 'form')],
            'search_view_id': [self.env.ref('VendorBid.view_requisition_quotation_search').id],
            'domain': [('rfp_id', '=', self.id), ('vb_vendor_confirmed', '=', True)],
            # recommended already: no Recommend button (the list's header reads the context)
            'context': {'create': False, 'delete': False, 'vb_recommended': self.state in ('recommendation', 'accepted')},
        }

    def action_view_recommended(self):
        """The recommended quotations only (smart button): compare them, print their CS, accept one"""
        action = self.action_view_all_rfq()
        action['name'] = f'Recommended quotations for {self.rfp_number}'
        action['domain'] = [('rfp_id', '=', self.id), ('recommended', '=', True)]
        action['context'] = dict(action['context'], vb_recommended=True)
        return action

    @api.depends('rfq_ids.recommended')
    def _compute_vb_recommended_count(self):
        for rfp in self:
            rfp.vb_recommended_count = len(rfp.rfq_ids.filtered('recommended'))

    @api.depends('product_line_ids', 'product_line_ids.subtotal_price')
    def _compute_total_amount(self):
        """
            Computes the total amount for the current RFP by summing the 'subtotal_price'
                of all product lines associated with the RFP.

            Args:
                self: The current instance of the RFP record.
        """
        for rfp in self:
            rfp.total_amount = sum(rfp.product_line_ids.mapped('subtotal_price'))

    @api.model
    def _get_rfq_domain(self):
        """
        Returns the domain to filter RFQs based on the current user's group and the RFP's state.

        If the user is an approver, it returns a domain to filter RFQs where the recommendation is true,
        but only if the RFP's state allows it.

        Args:
            self: The current instance of the RFP record.

        Returns:
            list: A domain list for filtering RFQs.
        """
        aprrover_states = ['recommendation', 'accepted']
        if self.env.user.has_group('VendorBid.group_supplies_approver'):
            return [('recommended', '=', True)] if self.state in aprrover_states else [('id', '=', -1)]
        return []

    def unlink(self):
        """
        Deleting a requisition withdraws it: its quotations are cancelled and deleted, and each
        vendor who sent one is told by email. Refused once a quotation became a purchase order
        (accepted): cancel the purchase order first.
        """
        # the vendors' drafts too
        quotations = self.env['purchase.order'].sudo().search([('rfp_id', 'in', self.ids)])
        ordered = quotations.filtered(lambda q: q.state in ('to approve', 'purchase'))
        if ordered:
            raise UserError(
                "A quotation of this requisition is already a purchase order (%s): cancel the "
                "purchase order first, then delete the requisition." % ', '.join(ordered.mapped('name'))
            )
        template = self.env.ref('VendorBid.email_template_requisition_withdrawn_supplier', raise_if_not_found=False)
        for quotation in quotations.filtered(lambda q: q.state != 'cancel' and q.partner_id.email):
            if template:
                # not linked to the quotation, which is deleted below
                template.sudo().with_context(
                    rfp_number=quotation.rfp_id.rfp_number,
                    company_name=self.env.company.name,
                ).send_mail(quotation.id, email_values={
                    'email_from': get_smtp_server_email(self.env),
                    'email_to': quotation.partner_id.email,
                    'model': False,
                    'res_id': False,
                })
        self._notify_invited_vendors_withdrawn(quotations)
        quotations.filtered(lambda q: q.state != 'cancel').button_cancel()
        quotations.unlink()
        return super().unlink()

    def _notify_invited_vendors_withdrawn(self, quotations):
        """The vendors told of an approved requisition who sent no quotation: it is withdrawn,
        no need to quote (those who quoted get the email of their cancelled quotation)"""
        template = self.env.ref('VendorBid.email_template_requisition_withdrawn_invited', raise_if_not_found=False)
        if not template:
            return
        quoted = quotations.partner_id.commercial_partner_id
        for rfp in self.sudo().filtered(lambda r: r.state in ('approved', 'closed', 'reopened', 'recommendation')):
            for supplier in get_supplier_users(self.env, rfp.product_category_id):
                commercial = supplier.partner_id.commercial_partner_id
                if commercial in quoted or not (supplier.email or supplier.login):
                    continue
                template.sudo().with_context(
                    supplier_name=commercial.name,
                    company_name=self.env.company.name,
                ).send_mail(rfp.id, email_values={
                    'email_from': get_smtp_server_email(self.env),
                    'email_to': supplier.email or supplier.login,
                    # not linked to the requisition, which is deleted
                    'model': False,
                    'res_id': False,
                })

    @api.model_create_multi
    def create(self, vals_list):
        """
        Overrides the create method to assign a unique sequence number to the 'rfp_number' field if it's set to 'New'.

        Args:
            vals_list (list): List of dictionaries containing the RFP values to be created.

        Returns:
            recordset: The created RFP records.
        """
        for vals in vals_list:
            if vals.get('rfp_number', 'New') == 'New':
                vals['rfp_number'] = self.env['ir.sequence'].next_by_code('supplies.rfp.number') or 'New'
        return super(SuppliesRfp, self).create(vals_list)

    @api.depends('rfq_ids', 'rfq_ids.vb_vendor_confirmed')
    def _compute_num_rfq(self):
        """
        Compute the number of RFQs associated with the current updates the 'num_rfq' field.
        Args:
            self: The current instance of the RFP record.
        """
        for rfp in self:
            rfp.num_rfq = len(rfp.rfq_ids)

    @rfp_state_flow('draft')
    def action_submit(self):
        """
        Submits the RFP, performs validation checks, and updates the RFP state to 'submitted'.
        Sends email notifications to the approvers and others involved in the submission process.

        Raises:
            UserError: If no product lines or invalid quantities are provided.

        Args:
            self: The current instance of the RFP record.
        """
        if not self.product_line_ids:
            raise UserError('Please add product lines before submitting.')

        if not all(self.product_line_ids.mapped('product_qty')):
            raise UserError('Product quantity must be greater than 0')

        self.write({'state': 'submitted', 'submitted_by': self.env.user.id,
                    'product_category_id': self.product_category_id.id, })

        email_values = {
            'email_from': get_smtp_server_email(self.env),
            'email_to': get_approver_emails(self.env),
            'subject': f'New Requisition Submitted {self.rfp_number}',
        }
        contexts = {
            'reviwer_name': self.env.user.name,
            'company_name': self.env.company.name,
        }
        template = self.env.ref('VendorBid.email_template_model_supplies_rfp_submission').sudo()
        template.with_context(**contexts).send_mail(self.id, email_values=email_values)
        self._schedule_manager_activity(
            'VendorBid.mail_activity_type_rfp_approval',
            f"Approve or reject {self.rfp_number}, submitted by {self.env.user.name}.")

    @rfp_state_flow('rejected', 'submitted')
    def action_return_to_draft(self):
        """
        Returns the RFP to the 'draft' state from 'rejected' or 'submitted' states.

        Args:
            self: The current instance of the RFP record.
        """
        self.state = 'draft'

    # the managers' activities, besides their email
    MANAGER_ACTIVITIES = {
        # activity type: the state it waits in
        'VendorBid.mail_activity_type_rfp_approval': 'submitted',
        'VendorBid.mail_activity_type_rfp_acceptance': 'recommendation',
    }

    def _activity_managers(self):
        """The Procurement Managers who decide: not who raised the requisition (maker-checker),
        unless there is no other manager"""
        self.ensure_one()
        group = self.env.ref('VendorBid.group_supplies_approver')
        managers = self.env['res.users'].sudo().search([('all_group_ids', 'in', group.id), ('share', '=', False)])
        return (managers - self.create_uid - self.submitted_by) or managers

    def _schedule_manager_activity(self, type_xmlid, note):
        """An activity for each manager, due in 3 days (the activity type), notified to them"""
        activity_type = self.env.ref(type_xmlid, raise_if_not_found=False)
        if not activity_type:
            return
        for rfp in self:
            for manager in rfp._activity_managers():
                rfp.sudo().activity_schedule(type_xmlid, date_deadline=activity_type._get_date_deadline(),
                                             note=note, user_id=manager.id)

    def _close_manager_activities(self, old_states):
        """The requisition left the state an activity waits in: mark it done with what happened
        (approved, rejected, accepted), or drop it (back to draft)"""
        for type_xmlid, waiting_state in self.MANAGER_ACTIVITIES.items():
            activity_type = self.env.ref(type_xmlid, raise_if_not_found=False)
            if not activity_type:
                continue
            for rfp in self:
                if old_states.get(rfp.id) != waiting_state or rfp.state == waiting_state:
                    continue
                activities = rfp.sudo().activity_ids.filtered(lambda a: a.activity_type_id == activity_type)
                if not activities:
                    continue
                if rfp.state == 'draft':
                    activities.unlink()
                else:
                    state = dict(rfp._fields['state']._description_selection(self.env)).get(rfp.state, rfp.state)
                    activities.action_feedback(feedback=f"{state} by {self.env.user.name}")

    def write(self, vals):
        old_states = {rfp.id: rfp.state for rfp in self} if 'state' in vals else {}
        res = super().write(vals)
        if old_states:
            self._close_manager_activities(old_states)
        return res

    def _raised_by_current_user(self):
        """Whether the current user created or submitted this requisition"""
        self.ensure_one()
        return self.env.user in (self.create_uid | self.submitted_by)

    def _check_maker_checker(self, what):
        """Maker-checker: who raises a requisition does not approve it, nor accept its quotation"""
        for rfp in self:
            if rfp._raised_by_current_user():
                raise UserError(
                    f"You raised requisition {rfp.rfp_number}: another Procurement Manager must {what}."
                )

    @rfp_state_flow('submitted')
    def action_approve(self):
        """
        Approves the RFP, updates the state to 'approved', and sends email notifications to the reviewer and suppliers.

        Args:
            self: The current instance of the RFP record.
        """
        self._check_maker_checker('approve it')
        self.write({'state': 'approved', 'date_approve': fields.Date.today(), 'review_by': self.env.user.id})
        # notify reviewer
        email_values = {
            'email_from': get_smtp_server_email(self.env),
            'email_to': self.create_uid.email or self.create_uid.login,
            'subject': f'Requisition Approved {self.rfp_number}',
        }
        contexts = {
            'rfp_number': self.rfp_number,
            'company_name': self.env.company.name,
        }
        template = self.env.ref('VendorBid.email_template_model_supplies_rfp_approved_reviewer').sudo()
        template.with_context(**contexts).send_mail(self.id, email_values=email_values)

        # notify suppliers
        template = self.env.ref('VendorBid.email_template_model_supplies_rfp_approved_supplier').sudo()
        suppliers = get_supplier_users(self.env, self.product_category_id)
        email_values['subject'] = f"New Purchase Requisition Available {self.rfp_number}"
        for supplier in suppliers:
            email_values['email_to'] = supplier.email or supplier.login
            # "Dear <vendor>" in the email
            template.with_context(**contexts, supplier_name=supplier.partner_id.commercial_partner_id.name) \
                .send_mail(self.id, email_values=email_values)

    @rfp_state_flow('submitted')
    def action_reject(self):
        """
        Rejects the RFP, updates the state to 'rejected', and sends email notifications to the reviewer.

        Args:
            self: The current instance of the RFP record.
        """
        self.write({'state': 'rejected', 'review_by': self.env.user.id, 'date_approve': fields.Date.today()})
        email_values = {
            'email_from': get_smtp_server_email(self.env),
            'email_to': self.create_uid.email or self.create_uid.login,
            'subject': f'Requisition Rejected {self.rfp_number}',
        }
        contexts = {
            'rfp_number': self.rfp_number,
            'company_name': self.env.company.name,
            'approver_name': self.env.user.name,
        }
        template = self.env.ref('VendorBid.email_template_model_supplies_rfp_rejected_reviewer').sudo()
        template.with_context(**contexts).send_mail(self.id, email_values=email_values)

    @rfp_state_flow('approved', 'reopened')
    def action_close(self):
        """
        Closes the RFP, updating its state to 'closed'.

        Args:
            self: The current instance of the RFP record.
        """
        self.state = 'closed'

    @rfp_state_flow('closed')
    def action_reopen(self):
        """A closed requisition open for quotations again: Reopened works as Approved (the
        vendors see it on the portal and quote, the officer scores and recommends), until it is
        closed again or quotations are recommended."""
        self.state = 'reopened'
        self.message_post(body=self.env._("Requisition reopened for quotations."))

    @rfp_state_flow('closed')
    def action_recommendation(self):
        """
        Changes the RFP state to 'recommendation' after at least one RFQ is approved.
        Sends an email notification to the approvers.

        Raises:
            UserError: If no RFQs have been approved.

        Args:
            self: The current instance of the RFP record.
        """
        approved_rfqs = self.rfq_ids.filtered(lambda rfq: rfq.recommended)
        if not approved_rfqs:
            raise UserError('Please approve at least one Quotation before recommending.')
        self.state = 'recommendation'
        email_values = {
            'email_from': get_smtp_server_email(self.env),
            'email_to': get_approver_emails(self.env),
            'subject': f'Quotation Recommendation for {self.rfp_number}',
        }
        contexts = {
            'rfp_number': self.rfp_number,
            'company_name': self.env.company.name,
        }
        template = self.env.ref('VendorBid.email_template_model_supplies_rfp_recommended').sudo()
        template.with_context(**contexts).send_mail(self.id, email_values=email_values)
        self._schedule_manager_activity(
            'VendorBid.mail_activity_type_rfp_acceptance',
            f"Quotations recommended for {self.rfp_number}: compare them and accept one.")

    @api.depends('cs_ids')
    def _compute_cs_count(self):
        for rfp in self:
            rfp.cs_count = len(rfp.cs_ids)

    def action_view_cs(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Comparative Statements of %s", self.rfp_number),
            'res_model': 'supplies.cs',
            'view_mode': 'list,form',
            'domain': [('rfp_id', '=', self.id)],
            'context': {'create': False},
        }

    def action_print_comparative_statement(self):
        """
        Comparative Statement (CS) of the requisition's recommended quotations, to sign: once
        quotations are recommended.
        """
        # the PDF only (Actions > Send CS for Approval on the quotations keeps a version for approval)
        return self._cs_quotations().action_vb_print_cs()

    def action_vb_send_cs_for_approval(self):
        """Send CS for Approval (the requisition's button, once quotations are recommended): the CS
        of the recommended quotations, a new version sent to the CS approval steps, the approvers
        emailed; refused while a CS waits for approval or once one is approved"""
        self.ensure_one()
        return self._cs_quotations()._vb_send_cs_for_approval()

    @api.depends('cs_ids.state', 'cs_ids.version', 'cs_ids.approval_ids.state')
    def _compute_vb_cs_status(self):
        for rfp in self:
            cs = rfp.sudo().cs_ids.filtered(lambda c: c.state != 'superseded').sorted('version', reverse=True)[:1]
            rfp.vb_cs_last_id = cs.id
            rfp.vb_cs_status = cs.state if cs.state in ('to_approve', 'approved', 'rejected') else False
            rfp.vb_cs_waiting_for = cs.current_approver_id.id if cs.state == 'to_approve' else False

    def _check_cs_printable(self):
        """The CS is printed once quotations are recommended (then approved by the CS steps); a
        rejected CS sends the requisition back to a new recommendation"""
        self.ensure_one()
        if self.state not in ('recommendation', 'accepted'):
            raise UserError(self.env._(
                "Recommend quotations of %s first: the Comparative Statement is printed after the "
                "recommendation, then goes for approval.", self.rfp_number))

    def _print_accepted_cs(self):
        """Accepted: no new version nor approval, the approved CS (the accepted quotation marked
        Approved); without one (no CS approval steps when accepted), the CS printed as it is"""
        self.ensure_one()
        cs = self.cs_ids.filtered(lambda c: c.state == 'approved').sorted('version', reverse=True)[:1]
        if not cs:
            return self.env.ref('VendorBid.action_report_comparative_statement').report_action(self._cs_quotations())
        return cs.action_download()

    def _cs_quotations(self):
        """The quotations on the CS: the recommended ones (the accepted one among them)"""
        self.ensure_one()
        quotations = self.rfq_ids.filtered('recommended')
        if self.state != 'accepted':
            quotations = quotations.filtered(lambda q: q.state != 'cancel')
        if not quotations:
            raise UserError(self.env._(
                "No recommended quotation on %s yet: the Comparative Statement shows the recommended "
                "quotations. Recommend them first.", self.rfp_number))
        return quotations

    def action_generate_cs_ai_summary(self):
        """
        Odoo AI reads the Comparative Statement (prices, totals, terms, scores, status) and writes a
        short analysis for the decision makers, printed on the CS. Generated again on each click;
        the officer can edit it.
        """
        self.ensure_one()
        cs = self._cs_quotations()._get_comparative_statement()
        instructions = (
            "You are a procurement analyst at a manufacturing company in Bangladesh. You write the "
            "summary of a Comparative Statement (CS): the quotations received for one purchase "
            "requisition, compared side by side. Be factual: use only the figures given, never invent "
            "any. Write in English, in Markdown, at most 180 words, as 4 to 6 short bullet points, no "
            "heading, no table: the lowest offer (L1) and how much cheaper it is than the others (amount "
            "and %); items where another vendor is cheaper than L1, or not quoted; delivery date, warranty "
            "and payment terms that set the offers apart; the scores; and whether the recommended or "
            "accepted vendor is L1, and if not, what may justify it. End with one line: 'Suggested:' and "
            "the vendor that gives the best value, with the reason in a few words."
        )
        summary = self._cs_ai_complete(instructions, self._cs_ai_prompt(cs))
        self.write({'cs_ai_summary': summary, 'cs_ai_summary_date': fields.Datetime.now()})
        return True

    def _cs_ai_complete(self, instructions, prompt):
        """One answer of Odoo AI (the AI app, IAP credits), as sanitized HTML"""
        if 'ai.session' not in self.env:
            raise UserError("The AI summary uses Odoo AI: install the AI app (Apps > AI) first.")
        from odoo.addons.ai.utils.ai_utils import get_text_from_parts, markdown_format
        try:
            parts = self.env['ai.session']._get_direct_response(
                instructions=instructions, message=[{'type': 'text', 'text': prompt}])
        except UserError:
            raise
        except Exception as e:  # noqa: BLE001  the AI service is remote: say why, don't crash
            raise UserError(f"Odoo AI could not write the summary: {e}") from e
        text = get_text_from_parts(parts)
        if not text or not isinstance(text, str):
            raise UserError("Odoo AI returned no summary: try again.")
        return markdown_format(text)

    def _cs_ai_prompt(self, cs):
        """The CS as plain text for the AI"""
        currency = cs['currency']

        def money(amount, in_currency=None):
            return f"{(in_currency or currency).name} {amount:,.2f}"

        lines = [
            f"Requisition {self.rfp_number}, category {self.product_category_id.display_name or '-'}, "
            f"required by {self.required_date or '-'}, status {dict(self._fields['state'].selection).get(self.state)}.",
            "",
            f"Vendors (rank by grand total in {currency.name}, L1 = lowest; each quotation in its own currency):",
        ]
        for v in cs['vendors']:
            order = v['order']
            status = ('accepted' if order.state in ('to approve', 'purchase') else
                      'recommended' if order.recommended else
                      'not selected' if order.state == 'cancel' else 'under evaluation')
            lines.append(
                f"- {v['rank']} {order.partner_id.name} ({order.name}): subtotal {money(order.amount_untaxed, v['currency'])}, "
                f"tax {money(order.amount_tax, v['currency'])}, delivery charge {money(v['delivery'], v['currency'])}, grand total "
                f"{money(v['grand_total'], v['currency'])} ({money(v['grand_total_cc'])}); delivery date {fields.Datetime.context_timestamp(self, order.date_planned).date() if order.date_planned else '-'}; "
                f"Incoterm {order.incoterm_id.code or '-'}; "
                f"warranty {order.warrenty_period or 0} months; payment terms {order.payment_term_id.name or '-'}; LC {order._lc_label() or '-'}; "
                f"system score {order.system_score:.1f}; evaluation score {order.score or '-'}; status {status}."
            )
        lines += ["", "Items (quantity, then unit price per vendor in the order above):"]
        for row in cs['rows']:
            prices = []
            for vendor, cell in zip(cs['vendors'], row['cells']):
                name = vendor['order'].partner_id.name
                prices.append(f"{name}: {money(cell['price_unit'], cell['currency'])}" if cell['quoted'] else f"{name}: not quoted")
            lines.append(f"- {row['product'].display_name}, {row['qty']:g} {row['uom']}: " + "; ".join(prices))
        return "\n".join(lines)

    def action_view_purchase_order(self):
        """
        Returns an action to view the purchase order related to the current RFP.

        Args:
            self: The current instance of the RFP record.

        Returns:
            dict: The action dictionary to view the related purchase order.
        """
        action = self.env['ir.actions.act_window']._for_xml_id('purchase.purchase_rfq')
        action['domain'] = [('rfp_id', '=', self.id), ('recommended', '=', True),
                            ('partner_id', '=', self.approved_supplier_id.id)]
        return action

    @api.model
    def get_rfp_sudo(self, domain, fields):
        """
        Returns RFP records using sudo access based on the provided domain and fields.

        Args:
            domain (list): A list of conditions for filtering the RFP records.
            fields (list): A list of fields to retrieve from the RFP records.

        Returns:
            list: A list of RFP records based on the specified domain and fields.
        """
        return self.sudo().search_read(domain, fields)
