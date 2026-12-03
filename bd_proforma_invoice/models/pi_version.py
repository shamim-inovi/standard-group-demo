from odoo import api, fields, models


class SaleOrderPiVersion(models.Model):
    """A Proforma Invoice as it was issued: its PDF, kept per version (v1, then v2 after a change)"""
    _name = 'sale.order.pi.version'
    _description = "Proforma Invoice Version"
    _order = 'order_id, version desc'

    order_id = fields.Many2one('sale.order', string="Sales Order", required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='order_id.company_id', store=True, index=True)
    partner_id = fields.Many2one(related='order_id.partner_id', string="Customer")
    pi_number = fields.Char(string="PI Number", required=True, readonly=True)
    version = fields.Integer(required=True, readonly=True)
    pi_date = fields.Date(string="PI Date", readonly=True)
    currency_id = fields.Many2one('res.currency', readonly=True)
    amount_total = fields.Monetary(string="Total", readonly=True)
    attachment_id = fields.Many2one('ir.attachment', string="PDF", readonly=True)
    content_hash = fields.Char(readonly=True, copy=False,
                               help="What the PI showed: the next version is issued only when it changes")
    note = fields.Char(string="What Changed", help="E.g. the quantity revised at the customer's request")
    create_uid = fields.Many2one('res.users', string="Issued By", readonly=True)
    create_date = fields.Datetime(string="Issued On", readonly=True)

    _version_uniq = models.Constraint('unique (order_id, version)', 'A PI version is issued once per order.')

    @api.depends('pi_number', 'version')
    def _compute_display_name(self):
        for pi in self:
            pi.display_name = '%s v%s' % (pi.pi_number, pi.version)

    def action_download(self):
        """The PDF kept for this version, downloaded as a report: the form it is called from
        reloads after (a URL in the same tab left the order's form as it was before Generate PI,
        as if the PI had not been kept)"""
        self.ensure_one()
        return self.env.ref('bd_proforma_invoice.action_report_pi_version').report_action(self, config=False)
