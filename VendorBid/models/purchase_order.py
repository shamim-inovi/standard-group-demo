from odoo import Command, models, fields, api, _
from odoo.exceptions import UserError, ValidationError
from ..utils.mail_utils import get_smtp_server_email


class PurchaseOrder(models.Model):
    """
    Inherits the 'purchase.order' model to integrate with the RFP (Request for Purchase)
    process, extend functionality for evaluating supplier proposals, and provide
    recommendation and scoring mechanisms.

    Enhancements include:
    ---------------------
    - Link to an RFP via `rfp_id`
    - Additional evaluation fields like `warrenty_period`, `score`, `system_score`, and `recommended`
    - Computation of a `system_score` based on price, delivery charge, and warranty period
    - Constraint to ensure only one recommendation per supplier per RFP
    - Automation for accepting an RFQ and updating related RFP and other RFQs
    - Tracking when the RFQ status last changed

    Fields
    ------
    rfp_id : Many2one
        Reference to the related RFP (supplies.rfp).

    warrenty_period : Integer
        Warranty period offered by the supplier, measured in months.

    score : Float
        Manual score for evaluation purposes, default is 0.

    system_score : Float (computed)
        Computed score based on normalized price, delivery charge, and warranty.

    recommended : Boolean
        Flag to mark the purchase order as recommended.

    last_changed_status_date : Datetime (computed & stored)
        Records the last date when the RFQ status changed.

    Methods
    -------
    _compute_last_changed_status_date()
        Sets the last_changed_status_date to today's date whenever the RFQ state changes.

    action_accept()
        Accepts the RFQ, confirms the PO, updates the RFP product lines,
        and cancels competing RFQs for the same RFP.

    _check_recommended()
        Ensures that a supplier is not recommended more than once for the same RFP.

    get_purchase_order_sudo(domain, fields)
        Sudo-enabled method to fetch purchase orders with specified domain and fields.

    write(vals)
        Overrides write to ensure that score cannot be set to a negative value.

    _compute_system_score()
        Calculates a weighted system score:
        - 40% weight for normalized price (lower is better),
        - 30% for normalized delivery charge (lower is better),
        - 30% for normalized warranty period (higher is better).

    Raises
    ------
    UserError:
        If a supplier is marked as recommended more than once for a given RFP.

    ValidationError:
        If an attempt is made to write a negative score.
    """
    _inherit = 'purchase.order'

    rfp_id = fields.Many2one('supplies.rfp', string='Requisition', index=True, copy=False)
    vb_rfp_number = fields.Char(related='rfp_id.rfp_number', string='Requisition Number')
    warrenty_period = fields.Integer(string='Warrenty Period (in months)')
    # how the vendor wants to be paid by LC (with the payment terms), picked on the portal
    lc_type = fields.Selection([('sight', 'LC at sight'), ('usance', 'Usance LC (deferred)')], string='LC Type')
    lc_tenor_days = fields.Integer(string='LC Tenor (days)', help="Days of a usance LC")
    score = fields.Float(string='Score', default=0)
    system_score = fields.Float(string='System Score', compute='_compute_system_score')
    system_score_detail = fields.Char(string='Score Breakdown', compute='_compute_system_score',
                                      help="Price 45, delivery date 25, credit (LC tenor / payment days) 15, "
                                           "warranty 15: each against the requisition's best quotation")
    amount_landed_cc = fields.Monetary(
        string='Landed Cost (normalised)', compute='_compute_amount_landed_cc', currency_field='company_currency_id',
        help="The total in the company currency with the marine insurance (CFR, CPT, FOB, FCA, EXW) and the "
             "freight (FOB, FCA, EXW) the vendor does not pay, at the company's estimated rates: quotations of "
             "different Incoterms compare like for like")
    is_l1 = fields.Boolean(string='Lowest (L1)', compute='_compute_system_score')
    recommended = fields.Boolean(string='Recommended', default=False)
    last_changed_status_date = fields.Datetime(
        string='Last Updated Date of Quotation Status',
        compute='_compute_last_changed_status_date',
        store=True
    )

    rfp_state = fields.Selection(related='rfp_id.state', string='Requisition Status')
    can_score = fields.Boolean(compute='_compute_can_score')

    @api.depends_context('uid')
    @api.depends('rfp_id.state')
    def _compute_can_score(self):
        # the officer scores the quotations while the requisition is open or closed (being
        # evaluated), until they are recommended; a manager only on a requisition they raised
        user = self.env.user
        is_officer = user.has_group('VendorBid.group_supplies_reviewer')
        is_manager = user.has_group('VendorBid.group_supplies_approver')
        for order in self:
            rfp = order.rfp_id
            order.can_score = bool(rfp) and rfp.state in ('approved', 'reopened', 'closed') and is_officer and (
                not is_manager or rfp._raised_by_current_user())

    def action_open_quotation(self):
        """View PO (a row of the requisition's quotations, an editable list): the order's form"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.name,
            'res_model': 'purchase.order',
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(self.env.ref('purchase.purchase_order_form').id, 'form')],
            'target': 'current',
        }

    def action_recommend_quotations(self):
        """
        Officer, from the requisition's quotations: recommend the selected ones, which moves the
        requisition to Recommendation and tells the managers (one step instead of ticking each
        quotation then pressing Recommend on the requisition). Each of them scored first.
        """
        rfp = self.rfp_id
        if not self or len(rfp) != 1:
            raise UserError(_("Select quotations of one requisition."))
        if not self.env.user.has_group('VendorBid.group_supplies_reviewer'):
            raise UserError(_("Only a Procurement Officer can recommend quotations."))
        if rfp.state in ('recommendation', 'accepted'):
            done = rfp.rfq_ids.filtered('recommended')
            raise UserError(_(
                "%(rfp)s is already recommended (%(orders)s). It can be recommended again only if its "
                "Comparative Statement is rejected.",
                rfp=rfp.rfp_number, orders=', '.join(done.mapped(lambda o: f"{o.name}, {o.partner_id.name}")) or '-'))
        if rfp.state not in ('approved', 'reopened', 'closed'):
            raise UserError(_("Quotations are recommended on an approved, reopened or closed requisition."))
        # the officer scores every quotation recommended first (the Your score column)
        unscored = self.filtered(lambda o: o.score <= 0)
        if unscored:
            raise UserError(_(
                "Score the quotations first (Your score column), then recommend. Not scored yet: %(orders)s.",
                orders=', '.join(unscored.mapped(lambda o: f"{o.name} ({o.partner_id.name})"))))
        if rfp.state in ('approved', 'reopened'):
            # recommending ends the call for quotations
            rfp.sudo().write({'state': 'closed'})
        # this selection replaces an earlier one (its Comparative Statement was rejected)
        (rfp.rfq_ids - self).filtered('recommended').write({'recommended': False})
        self.write({'recommended': True})
        rfp.action_recommendation()
        return {'type': 'ir.actions.client', 'tag': 'soft_reload'}

    def action_compare_quotations(self):
        """
        Procurement Officer or Manager, from the requisition's quotations: link the selected ones as
        alternatives (Odoo Purchase) and compare them line by line, product by product, before
        recommending or accepting one.
        """
        if len(self) < 2 or len(self.rfp_id) != 1:
            raise UserError(_("Select at least two quotations of one requisition to compare."))
        if len(self.purchase_group_id) != 1 or self.purchase_group_id.order_ids != self:
            self.env['purchase.order.group'].sudo().create({'order_ids': [Command.set(self.ids)]})
        action = self[0].action_compare_alternative_lines()
        action['name'] = _("Compare quotations for %s", self.rfp_id.rfp_number)
        if not self.env.user.has_group('VendorBid.group_supplies_approver'):
            # an officer compares, a manager decides: no Choose / Clear, no quantities edited
            action['views'] = [(self.env.ref('VendorBid.purchase_order_line_compare_view_only').id, 'list')]
        return action

    def action_print_comparative_statement(self):
        """The Comparative Statement
        (CS) of the selected quotations, kept on the requisition, once
        quotations are recommended: a new version (its PDF, sent for approval) unless the latest
        one has the same quotations, unchanged since. After the acceptance no new version and no
        approval: the approved CS, the accepted quotation marked Approved."""
        self._vb_check_cs_quotations()
        rfp = self.rfp_id
        if len(rfp) != 1:
            return self.env.ref('VendorBid.action_report_comparative_statement').report_action(self)
        rfp._check_cs_printable()
        if rfp.state == 'accepted':
            return rfp._print_accepted_cs()
        return self.env['supplies.cs']._for_quotations(self).action_download()

    def _vb_send_cs_for_approval(self):
        """The requisition's Send CS for Approval: the CS of these (the recommended) quotations kept
        as a new version of the requisition's CS and sent to the CS approval steps, the approvers
        emailed; nothing printed (Print > Comparative Statement prints). Refused when the
        requisition's CS is already approved, or a CS waits for approval (approved or rejected
        first)."""
        self._vb_check_cs_quotations()
        rfp = self.rfp_id
        if len(rfp) != 1:
            raise UserError(_("The quotations of one requisition go on its CS."))
        rfp._check_cs_printable()
        if rfp.state == 'accepted':
            raise UserError(_("%s is accepted: its CS is approved. Print > Comparative Statement prints it.",
                              rfp.rfp_number))
        cs_all = rfp.sudo().cs_ids.sorted('version', reverse=True)
        approved = cs_all.filtered(lambda c: c.state == 'approved')[:1]
        if approved:
            raise UserError(_(
                "%(cs)s is already approved: no need to send it for approval again. "
                "Print > Comparative Statement prints it.", cs=approved.name))
        pending = cs_all.filtered(lambda c: c.state == 'to_approve')[:1]
        if pending:
            raise UserError(_(
                "%(cs)s is already sent for approval and waits for %(user)s: no new CS until it is approved "
                "or rejected.", cs=pending.name, user=pending.current_approver_id.name or '-'))
        cs = self.env['supplies.cs']._issue(rfp, self)
        return cs._sent_notification()

    def _vb_check_cs_quotations(self):
        """The CS: quotations of one requisition (checked by the CS values), recommended ones only"""
        self._get_comparative_statement()  # refuses quotations of several requisitions
        not_recommended = self.filtered(lambda o: o.rfp_id and not o.recommended)
        if not_recommended:
            raise UserError(_(
                "The Comparative Statement shows recommended quotations only. Not recommended: %(orders)s. "
                "Select the recommended ones (the Recommended button of the requisition).",
                orders=', '.join(not_recommended.mapped(lambda o: f"{o.name} ({o.partner_id.name})"))))

    def action_vb_print_cs(self):
        """Print > Comparative Statement: the PDF of the selected recommended quotations, nothing kept
        nor sent for approval (Actions > Send CS for Approval does). Once accepted: the approved CS."""
        self._vb_check_cs_quotations()
        rfp = self.rfp_id
        if len(rfp) == 1:
            rfp._check_cs_printable()
            if rfp.state == 'accepted':
                return rfp._print_accepted_cs()
        # its own layout (web.basic_layout): no document layout to configure first
        return self.env.ref('VendorBid.action_report_comparative_statement').report_action(self, config=False)

    def _check_cs_approved(self):
        """With CS approval steps configured, a quotation is accepted on an approved CS that
        includes it"""
        self.ensure_one()
        if not self.env['supplies.cs.approver'].sudo().search_count([('company_id', 'in', (False, self.company_id.id))]):
            return
        approved = self.env['supplies.cs'].sudo().search(
            [('rfp_id', '=', self.rfp_id.id), ('state', '=', 'approved'), ('order_ids', 'in', self.ids)], limit=1)
        if not approved:
            raise UserError(_("%(order)s is on no approved Comparative Statement of %(rfp)s: send the CS for "
                              "approval (Actions > Send CS for Approval) and accept once it is approved.",
                              order=self.name, rfp=self.rfp_id.rfp_number))

    def _check_accept_rights(self):
        if not self.env.user.has_group('VendorBid.group_supplies_approver'):
            raise UserError(_("Only a Procurement Manager accepts a quotation: the officer scores and recommends."))

    def action_accept_quotation(self):
        """Manager, from the requisition's quotations: accept the selected recommended one. Not
        the lowest offer (L1): a justification first."""
        if len(self) != 1:
            raise UserError(_("Select the one quotation to accept."))
        self._check_accept_rights()
        if not self.recommended or self.rfp_id.state != 'recommendation':
            raise UserError(_("Accept a recommended quotation of a requisition in Recommendation."))
        self._check_cs_approved()
        justification = self.env.context.get('accept_justification')
        if not self.is_l1 and not justification:
            return {
                'type': 'ir.actions.act_window',
                'name': _("Not the lowest offer: why?"),
                'res_model': 'supplies.accept.justification.wizard',
                'view_mode': 'form',
                'target': 'new',
                'context': {'default_order_id': self.id},
            }
        if justification:
            self.rfp_id.sudo().accept_justification = justification
            self.rfp_id.message_post(body=_("%(order)s (%(vendor)s) accepted, not the lowest offer (L1): %(reason)s",
                                            order=self.name, vendor=self.partner_id.name, reason=justification))
        self.action_accept()
        return {'type': 'ir.actions.client', 'tag': 'soft_reload'}

    @api.depends('state')
    def _compute_last_changed_status_date(self):
        for rfq in self:
            rfq.last_changed_status_date = fields.Date.today()

    def _lc_label(self):
        """The LC payment as text: 'LC at sight', 'Usance LC, 90 days', or ''"""
        self.ensure_one()
        if self.lc_type == 'usance':
            return self.env._("Usance LC, %s days", self.lc_tenor_days) if self.lc_tenor_days else self.env._("Usance LC")
        return dict(self._fields['lc_type']._description_selection(self.env)).get(self.lc_type, '')

    def action_accept(self):
        self._check_accept_rights()
        # maker-checker: not by who raised the requisition
        self.rfp_id._check_maker_checker('accept its quotation')
        self.rfp_id.write({
            'state': 'accepted',
            'approved_supplier_id': self.partner_id.id,
            'date_accept': fields.Date.today()
        })
        # the other quotations are cancelled below: no "what about the alternatives?" wizard; a bond
        # license over its balance (standardmh_bond_license, Warn mode): logged on the PO, no wizard
        self.with_context(skip_alternative_check=True, bond_limit_no_wizard=True).button_confirm()
        # updating RFP product line prices, in the accepted quotation's currency
        self.rfp_id.write({'currency_id': self.currency_id.id})
        self.rfp_id.product_line_ids.write({'currency_id': self.currency_id.id})
        for line in self.rfp_id.product_line_ids:
            rfq_line = self.order_line.filtered(lambda x: x.product_id == line.product_id)
            line.write({
                'unit_price': rfq_line.price_unit,
                'delivery_charge': rfq_line.delivery_charge,
            })
        # cancelling other RFQs
        other_rfqs = self.env['purchase.order'].search([
            ('rfp_id', '=', self.rfp_id.id),
            ('id', '!=', self.id),
        ])
        other_rfqs._notify_not_selected()
        other_rfqs.button_cancel()
        # the approved CS printed again: this quotation marked Approved, the others not selected
        approved_cs = self.env['supplies.cs'].sudo().search(
            [('rfp_id', '=', self.rfp_id.id), ('state', '=', 'approved'), ('order_ids', 'in', self.ids)],
            order='version desc', limit=1)
        if approved_cs:
            approved_cs._render_pdf()
            approved_cs.message_post(body=_("%(order)s (%(vendor)s) approved by %(user)s: the CS printed again.",
                                            order=self.name, vendor=self.partner_id.name, user=self.env.user.name))
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'supplies.rfp',
            'view_mode': 'form',
            'res_id': self.rfp_id.id,
            'target': 'current',
        }

    def _notify_not_selected(self):
        """Another quotation of the requisition was accepted: tell these vendors, so they do not
        wait for an answer"""
        template = self.env.ref('VendorBid.email_template_quotation_not_selected', raise_if_not_found=False)
        if not template:
            return
        for quotation in self.sudo().filtered(lambda q: q.state != 'cancel' and q.partner_id.email):
            template.with_context(
                rfp_number=quotation.rfp_id.rfp_number,
                company_name=self.env.company.name,
            ).send_mail(quotation.id, email_values={
                'email_from': get_smtp_server_email(self.env),
                'email_to': quotation.partner_id.email,
            })

    @api.constrains('recommended')
    def _check_recommended(self):
        for order in self:
            if order.recommended:
                existing_recommendation = self.env['purchase.order'].search([
                    ('recommended', '=', True),
                    ('rfp_id', '=', order.rfp_id.id),
                    ('partner_id', '=', order.partner_id.id),
                    ('id', '!=', order.id),
                ])
                if existing_recommendation:
                    raise UserError(
                        f'The supplier {order.partner_id.name} is recommended multiple times for the same Requisition.'
                    )

    @api.model
    def get_purchase_order_sudo(self, domain, fields):
        return self.sudo().search_read(domain, fields)

    def write(self, vals):
        if 'score' in vals and vals['score'] is not None and vals['score'] < 0:
            raise ValidationError(_("Score of this Quotation can not be negative"))
        res = super(PurchaseOrder, self).write(vals)
        if {'lc_type', 'lc_tenor_days', 'payment_term_id'} & set(vals):
            self._sync_lc_payment_term()
        return res

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._sync_lc_payment_term()
        return orders

    def _lc_payment_term(self):
        """The payment term of the LC: at sight (0 days) or usance (its tenor), made the first time"""
        self.ensure_one()
        days = self.lc_tenor_days if self.lc_type == 'usance' else 0
        name = _("Usance LC %s days", days) if self.lc_type == 'usance' else _("LC at sight")
        Term = self.env['account.payment.term'].sudo()
        term = Term.search([('name', '=', name), ('company_id', 'in', (False, self.company_id.id))], limit=1)
        return term or Term.create({
            'name': name,
            'line_ids': [Command.create({'value': 'percent', 'value_amount': 100, 'nb_days': days})],
        })

    def _sync_lc_payment_term(self):
        """An LC chosen: the payment term is the LC's (sight, or usance and its tenor), never
        another one that conflicts with it"""
        for order in self.filtered(lambda o: o.lc_type and o.state in ('draft', 'sent', 'to approve')):
            days = order.lc_tenor_days if order.lc_type == 'usance' else 0
            current = order.payment_term_id
            if current and max(current.line_ids.mapped('nb_days') or [0]) == days:
                continue  # the term picked matches the LC
            super(PurchaseOrder, order).write({'payment_term_id': order._lc_payment_term().id})

    @api.model
    def _vendor_quotation_currencies(self, partner):
        """The currencies a vendor can quote in on the portal (the company's and the active
        ones), and the one proposed: the vendor's own (Supplier Currency, Purchase tab), else the
        company's"""
        company = self.env.company
        currencies = company.currency_id | self.env['res.currency'].sudo().search([])
        own = partner.commercial_partner_id.with_company(company).property_purchase_currency_id
        return currencies, (own if own in currencies else company.currency_id)

    def _to_company_currency(self, amount):
        """An amount of this quotation in the company's currency, at today's rate: quotations
        in different currencies compare in it"""
        self.ensure_one()
        company = self.company_id or self.env.company
        return self.currency_id._convert(amount, company.currency_id, company, fields.Date.context_today(self))

    # incoterms whose price leaves the insurance, or the freight too, to the buyer
    INSURANCE_INCOTERMS = ('CFR', 'CPT', 'FOB', 'FCA', 'EXW', 'FAS')
    FREIGHT_INCOTERMS = ('FOB', 'FCA', 'EXW', 'FAS')

    @api.depends('amount_total_cc', 'incoterm_id', 'company_id')
    def _compute_amount_landed_cc(self):
        for order in self:
            company = order.company_id or self.env.company
            code = (order.incoterm_id.code or '').upper()
            rate = 0.0
            if code in self.INSURANCE_INCOTERMS:
                rate += company.vb_insurance_percent
            if code in self.FREIGHT_INCOTERMS:
                rate += company.vb_freight_percent
            order.amount_landed_cc = order.amount_total_cc * (1 + rate / 100)

    def _credit_days(self):
        """The days the vendor gives to pay: the usance LC's tenor, else the payment term's"""
        self.ensure_one()
        if self.lc_type == 'usance':
            return self.lc_tenor_days or 0
        if self.lc_type == 'sight':
            return 0
        return max(self.payment_term_id.line_ids.mapped('nb_days') or [0])

    @api.depends('order_line.price_unit', 'order_line.product_qty', 'order_line.delivery_charge', 'warrenty_period',
                 'date_planned', 'lc_type', 'lc_tenor_days', 'payment_term_id', 'incoterm_id', 'amount_total_cc',
                 'rfp_id.rfq_ids.amount_total_cc', 'rfp_id.rfq_ids.date_planned', 'rfp_id.rfq_ids.state')
    def _compute_system_score(self):
        """Each quotation against the requisition's others: price 45 (the lowest landed cost
        gets all), delivery date 25 (the earliest), credit 15 (the longest LC tenor or payment
        days), warranty 15 (the longest)"""
        today = fields.Date.context_today(self)

        def days(quotation):
            planned = quotation.date_planned.date() if quotation.date_planned else today
            return max((planned - today).days, 0) + 1

        for order in self:
            if not order.order_line:
                order.system_score = 0
                order.system_score_detail = False
                order.is_l1 = False
                continue
            peers = order.rfp_id.rfq_ids.filtered(lambda q: q.state != 'cancel' and q.order_line) | order
            landed = {q: q.amount_landed_cc for q in peers}
            positive = [v for v in landed.values() if v > 0]
            best_price = min(positive) if positive else 0.0
            price = best_price / landed[order] if landed[order] > 0 else 0.0
            delivery = min(days(q) for q in peers) / days(order)
            credits = {q: q._credit_days() for q in peers}
            credit = credits[order] / max(credits.values()) if max(credits.values()) else 1.0
            warranties = {q: q.warrenty_period or 0 for q in peers}
            warranty = warranties[order] / max(warranties.values()) if max(warranties.values()) else 1.0
            order.system_score = round(45 * price + 25 * delivery + 15 * credit + 15 * warranty, 1)
            order.system_score_detail = self.env._(
                "Price %(price)s/45, delivery %(delivery)s/25, credit %(credit)s/15, warranty %(warranty)s/15",
                price=round(45 * price, 1), delivery=round(25 * delivery, 1),
                credit=round(15 * credit, 1), warranty=round(15 * warranty, 1))
            order.is_l1 = bool(best_price) and abs(landed[order] - best_price) < 0.01

    def _is_import(self):
        """Bought from a vendor abroad (an import, under bond): no VAT on the order"""
        self.ensure_one()
        country = self.partner_id.commercial_partner_id.country_id
        company_country = (self.company_id or self.env.company).country_id
        return bool(country and company_country and country != company_country)

    def action_vb_view_requisition(self):
        """The quotation's purchase requisition (PO smart button)"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'supplies.rfp',
            'res_id': self.rfp_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
        }


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    # the quotation's terms on its lines: columns, filters and groups of Compare
    vb_incoterm_id = fields.Many2one(related='order_id.incoterm_id', string='Incoterm', store=True)
    vb_lc_type = fields.Selection(related='order_id.lc_type', string='LC Type', store=True)
    vb_lc_tenor_days = fields.Integer(related='order_id.lc_tenor_days', string='LC Tenor (days)', store=True)
    vb_payment_term_id = fields.Many2one(related='order_id.payment_term_id', string='Payment Terms', store=True)

    def _check_vb_compare_rights(self):
        """Choose / Clear on a requisition's quotations (Compare) change the vendors' quantities:
        a Procurement Manager's decision, the officer only compares"""
        if self.order_id.rfp_id and not self.env.su \
                and not self.env.user.has_group('VendorBid.group_supplies_approver'):
            raise UserError(_("Only a Procurement Manager chooses among the quotations of a requisition: "
                              "you can compare them."))

    def action_choose(self):
        self._check_vb_compare_rights()
        return super(PurchaseOrderLine, self.with_context(vb_allow_vendor_edit=True)).action_choose()

    def action_clear_quantities(self):
        self._check_vb_compare_rights()
        lines = self.filtered(lambda l: l.order_id.rfp_id and l.product_qty and l.state not in ('cancel', 'purchase'))
        result = super(PurchaseOrderLine, self.with_context(vb_allow_vendor_edit=True)).action_clear_quantities()
        # the vendor's quantities changed by a manager (Compare): said on each quotation
        for order, order_lines in lines.grouped('order_id').items():
            order.message_post(body=_("Quantities cleared by %(user)s (Compare): %(lines)s.",
                                      user=self.env.user.name,
                                      lines=", ".join(order_lines.mapped('product_id.display_name'))))
        return result

    def _compute_tax_id(self):
        """An import (a vendor abroad): no VAT, so none in the stock's value either"""
        super()._compute_tax_id()
        for line in self.filtered(lambda l: l.order_id and l.order_id._is_import()):
            line.tax_ids = False
