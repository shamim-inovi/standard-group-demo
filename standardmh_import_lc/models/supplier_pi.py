from odoo import api, fields, models
from odoo.exceptions import UserError


class PurchaseSupplierPi(models.Model):
    """The supplier's Proforma Invoice for a confirmed PO, uploaded on the portal: one version per
    upload (the earlier one superseded), accepted or sent back for an amendment by procurement"""
    _name = 'purchase.supplier.pi'
    _description = 'Supplier Proforma Invoice'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'procurement.mail.mixin']
    _order = 'order_id, version desc'

    order_id = fields.Many2one('purchase.order', string='Purchase Order', required=True, index=True,
                               ondelete='cascade')
    partner_id = fields.Many2one(related='order_id.partner_id', string='Vendor', store=True, index=True)
    company_id = fields.Many2one(related='order_id.company_id', store=True)
    version = fields.Integer(required=True, readonly=True, default=1)
    name = fields.Char(compute='_compute_name', store=True)
    pi_number = fields.Char(string='PI Number', required=True, tracking=True)
    pi_date = fields.Date(string='PI Date', required=True, tracking=True)
    amount = fields.Monetary(required=True, tracking=True)
    currency_id = fields.Many2one('res.currency', required=True,
                                  default=lambda self: self.env.context.get('default_currency_id')
                                  or self.env.company.currency_id)
    attachment_ids = fields.Many2many('ir.attachment', 'purchase_supplier_pi_attachment_rel', 'pi_id',
                                      'attachment_id', string='Files')
    supplier_note = fields.Text(string='Supplier Note')
    buyer_comment = fields.Text(string='Buyer Comment', tracking=True)
    state = fields.Selection([
        ('submitted', 'Submitted'),
        ('accepted', 'Accepted'),
        ('amendment_requested', 'Amendment Requested'),
        ('superseded', 'Superseded'),
    ], default='submitted', required=True, readonly=True, tracking=True, index=True)
    is_latest = fields.Boolean(compute='_compute_is_latest')
    uploaded_by_partner_id = fields.Many2one('res.partner', string='Uploaded By', readonly=True)

    _version_unique = models.Constraint('UNIQUE(order_id, version)', "A purchase order has one PI of each version.")

    @api.depends('order_id.name', 'version', 'pi_number')
    def _compute_name(self):
        for pi in self:
            pi.name = f"{pi.order_id.name} / PI v{pi.version}" + (f" ({pi.pi_number})" if pi.pi_number else '')

    @api.depends('state')
    def _compute_is_latest(self):
        for pi in self:
            pi.is_latest = pi.state != 'superseded'

    @api.model
    def _submit(self, order, values, files, partner):
        """A new version from the supplier (portal): the earlier ones superseded, procurement told"""
        order = order.sudo()
        if order.state != 'purchase':
            raise UserError(self.env._("A Proforma Invoice is uploaded for a confirmed purchase order only."))
        if order.import_lc_ids.filtered(lambda lc: lc.state != 'cancelled'):
            raise UserError(self.env._("The import LC of %s is opened from the accepted PI: no new version.", order.name))
        Pi = self.sudo()
        previous = Pi.search([('order_id', '=', order.id)])
        if previous.filtered(lambda p: p.state == 'accepted'):
            raise UserError(self.env._("The PI of %s is already accepted.", order.name))
        pi = Pi.create(dict(values, order_id=order.id, uploaded_by_partner_id=partner.id,
                            version=max(previous.mapped('version') or [0]) + 1))
        attachments = self.env['ir.attachment'].sudo().create([{
            'name': name, 'raw': data, 'res_model': pi._name, 'res_id': pi.id,
        } for name, data in files])
        pi.attachment_ids = attachments
        older = previous.filtered(lambda p: p.state != 'superseded')
        if older:
            older.write({'state': 'superseded'})
            older.message_post(body=self.env._("Superseded by version %s.", pi.version))
        pi.message_post(body=self.env._("Version %(version)s uploaded by %(partner)s.",
                                        version=pi.version, partner=partner.name), attachment_ids=attachments.ids)
        order.message_post(body=self.env._("Supplier PI v%(version)s uploaded: %(number)s.",
                                           version=pi.version, number=pi.pi_number))
        template = self.env.ref('standardmh_import_lc.mail_template_pi_uploaded', raise_if_not_found=False)
        pi._send_template(template, pi._procurement_recipients(order))
        return pi

    def _check_latest_submitted(self):
        for pi in self:
            if pi.state != 'submitted':
                raise UserError(self.env._("%s is not waiting for a review.", pi.name))

    def action_accept(self):
        self._check_latest_submitted()
        for pi in self:
            pi.state = 'accepted'
            pi.order_id.message_post(body=self.env._("Supplier PI accepted: %s.", pi.name))
            template = self.env.ref('standardmh_import_lc.mail_template_pi_accepted', raise_if_not_found=False)
            pi._send_template(template, pi.order_id.partner_id)
        return True

    def action_request_amendment(self):
        self.ensure_one()
        self._check_latest_submitted()
        return self.env['procurement.comment.wizard']._open(
            self, '_request_amendment', self.env._("Amendment of %s", self.name), self.env._("Request Amendment"))

    def _request_amendment(self, comment):
        self.ensure_one()
        self._check_latest_submitted()
        self.write({'state': 'amendment_requested', 'buyer_comment': comment})
        self.order_id.message_post(body=self.env._("Amendment of %(pi)s requested: %(comment)s",
                                                   pi=self.name, comment=comment))
        template = self.env.ref('standardmh_import_lc.mail_template_pi_amendment', raise_if_not_found=False)
        self._send_template(template, self.order_id.partner_id)

    def _portal_url(self):
        self.ensure_one()
        return self.order_id.get_base_url() + self.order_id.get_portal_url(anchor='supplier_pi')
