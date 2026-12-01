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
    warrenty_period = fields.Integer(string='Warrenty Period (in months)')
    # how the vendor wants to be paid by LC (with the payment terms), picked on the portal
    lc_type = fields.Selection([('sight', 'LC at sight'), ('usance', 'Usance LC (deferred)')], string='LC Type')
    lc_tenor_days = fields.Integer(string='LC Tenor (days)', help="Days of a usance LC")
    score = fields.Float(string='Score', default=0)
    system_score = fields.Float(string='System Score', compute='_compute_system_score')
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
        quotation then pressing Recommend on the requisition).
        """
        rfp = self.rfp_id
        if not self or len(rfp) != 1:
            raise UserError(_("Select quotations of one requisition."))
        if not self.env.user.has_group('VendorBid.group_supplies_reviewer'):
            raise UserError(_("Only a Procurement Officer can recommend quotations."))
        if rfp.state not in ('approved', 'reopened', 'closed'):
            raise UserError(_("Quotations are recommended on an approved, reopened or closed requisition."))
        if rfp.state in ('approved', 'reopened'):
            # recommending ends the call for quotations
            rfp.sudo().write({'state': 'closed'})
        self.write({'recommended': True})
        rfp.action_recommendation()
        return {'type': 'ir.actions.client', 'tag': 'soft_reload'}

    def action_compare_quotations(self):
        """
        Manager, from the requisition's quotations: link the selected ones as alternatives (Odoo
        Purchase) and compare them line by line, product by product, before accepting one.
        """
        if len(self) < 2 or len(self.rfp_id) != 1:
            raise UserError(_("Select at least two quotations of one requisition to compare."))
        if len(self.purchase_group_id) != 1 or self.purchase_group_id.order_ids != self:
            self.env['purchase.order.group'].sudo().create({'order_ids': [Command.set(self.ids)]})
        action = self[0].action_compare_alternative_lines()
        action['name'] = _("Compare quotations for %s", self.rfp_id.rfp_number)
        return action

    def action_print_comparative_statement(self):
        """The Comparative Statement (CS) of the selected quotations, kept on the requisition: a
        new version (its PDF, sent for approval) unless the latest one has the same quotations,
        unchanged since"""
        self._get_comparative_statement()  # refuses quotations of several requisitions
        if len(self.rfp_id) != 1:
            return self.env.ref('VendorBid.action_report_comparative_statement').report_action(self)
        return self.env['supplies.cs']._for_quotations(self).action_download()

    def _check_cs_approved(self):
        """With CS approval steps configured, a quotation is accepted on an approved CS that
        includes it"""
        self.ensure_one()
        if not self.env['supplies.cs.approver'].sudo().search_count([('company_id', 'in', (False, self.company_id.id))]):
            return
        approved = self.env['supplies.cs'].sudo().search(
            [('rfp_id', '=', self.rfp_id.id), ('state', '=', 'approved'), ('order_ids', 'in', self.ids)], limit=1)
        if not approved:
            raise UserError(_("%(order)s is on no approved Comparative Statement of %(rfp)s: print the CS "
                              "(it goes for approval) and accept once it is approved.",
                              order=self.name, rfp=self.rfp_id.rfp_number))

    def action_accept_quotation(self):
        """Manager, from the requisition's quotations: accept the selected recommended one"""
        if len(self) != 1:
            raise UserError(_("Select the one quotation to accept."))
        if not self.recommended or self.rfp_id.state != 'recommendation':
            raise UserError(_("Accept a recommended quotation of a requisition in Recommendation."))
        self._check_cs_approved()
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
        return super(PurchaseOrder, self).write(vals)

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

    @api.depends('order_line.price_unit', 'order_line.delivery_charge', 'warrenty_period')
    def _compute_system_score(self):
        for order in self:
            if not order.order_line:
                order.system_score = 0
                continue

            # in the company's currency: a USD price is not comparable as such with a BDT one
            price = [order._to_company_currency(line.price_unit) for line in order.order_line]
            deliveries = [order._to_company_currency(line.delivery_charge) for line in order.order_line]
            warranty = order.warrenty_period or 0

            sum_price = sum(price)
            sum_delivery = sum(deliveries)

            max_price, max_delivery, max_warranty = 100000000, 1000000, 100

            normalized_price = min(sum_price / max_price, 1.0)
            normalized_delivery = min(sum_delivery / max_delivery, 1.0)
            normalized_warranty = min(warranty / max_warranty, 1.0)

            order.system_score = 100 * round(
                0.4 * (1 - normalized_price) +
                0.3 * (1 - normalized_delivery) +
                0.3 * normalized_warranty, 3)
