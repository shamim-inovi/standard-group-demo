from markupsafe import Markup

from odoo import api, fields, models
from odoo.tools import format_date


class BtbLcWizard(models.TransientModel):
    """Record the back-to-back LC the customer opened: on the Export LC record of the orders, one
    for all of them"""
    _name = 'sale.btb.lc.wizard'
    _description = "Record Back-to-Back LC"

    order_ids = fields.Many2many('sale.order', string="Sales Orders", required=True)
    partner_id = fields.Many2one('res.partner', compute='_compute_partner_id')
    company_partner_id = fields.Many2one('res.partner', compute='_compute_partner_id')
    currency_id = fields.Many2one('res.currency', compute='_compute_partner_id')
    amount_total = fields.Monetary(string="Orders Total", compute='_compute_partner_id')
    btb_lc_number = fields.Char(string="Back-to-Back LC No", required=True)
    btb_lc_date = fields.Date(string="LC Date", required=True)
    lc_type = fields.Selection([('sight', "At sight"), ('usance', "Deferred / usance")], string="LC Type")
    tenor_days = fields.Integer(string="Tenor (days)")
    tenor_basis = fields.Selection(
        [('acceptance', "From the date of acceptance"),
         ('delivery', "From the delivery date"),
         ('challan', "From the delivery challan date")], string="Tenor Basis")
    lc_opening_bank_id = fields.Many2one('res.partner.bank', string="LC Opening Bank",
                                         domain="[('partner_id', '=', partner_id)]")
    lc_advising_bank_id = fields.Many2one('res.partner.bank', string="Advising Bank",
                                          domain="[('partner_id', '=', company_partner_id)]")
    lc_expiry_date = fields.Date(string="LC Expiry Date")
    lc_tolerance = fields.Float(string="Tolerance (%)", digits=(16, 2))
    btb_lc_amount = fields.Monetary(string="LC Value", help="The LC's value: checked against the orders' total")
    amount_note = fields.Char(compute='_compute_amount_note')
    lc_attachment_ids = fields.Many2many(
        'ir.attachment', 'sale_btb_lc_wizard_attachment_rel', 'wizard_id', 'attachment_id',
        string="LC Documents",
        help="The LC copy first (and its amendments): on the Export LC, and a copy on each order (its "
             "chatter, and its Documents folder when Order Document Folders is installed) and on its Master PI")

    @api.depends('order_ids')
    def _compute_partner_id(self):
        for wizard in self:
            wizard.partner_id = wizard.order_ids.partner_id.commercial_partner_id[:1]
            wizard.company_partner_id = wizard.order_ids.company_id.partner_id[:1]
            wizard.currency_id = wizard.order_ids.currency_id[:1]
            wizard.amount_total = sum(wizard.order_ids.mapped('amount_total'))

    @api.depends('btb_lc_amount', 'amount_total')
    def _compute_amount_note(self):
        for wizard in self:
            wizard.amount_note = False
            if wizard.btb_lc_amount and wizard.currency_id.compare_amounts(
                    wizard.btb_lc_amount, wizard.amount_total):
                wizard.amount_note = self.env._(
                    "The LC value differs from the orders' total (%(total)s): check the orders or an amendment.",
                    total=wizard.currency_id.format(wizard.amount_total))

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        orders = self.env['sale.order'].browse(self.env.context.get('active_ids', []))
        if 'order_ids' in fields_list and orders:
            orders = self._lc_orders(orders)
            orders._check_btb_lc_orders()
            res.update({'order_ids': [fields.Command.set(orders.ids)], **self._lc_defaults(orders)})
        return res

    @api.model
    def _lc_orders(self, orders):
        """The orders under the LC: the selected ones, those of their Master PI and of their LC"""
        together = self.env['sale.export.lc']._orders_together(orders)
        return together.filtered(lambda o: o.state != 'cancel' or o in orders).with_env(self.env)

    @api.model
    def _lc_defaults(self, orders):
        """What the LC has already, else what the PI of the first order asks for"""
        lc = orders.export_lc_id.sorted(lambda l: (not l.lc_received, l.id))[:1]
        first = orders.sorted(lambda o: (o.date_order, o.id))[:1]
        term = first.payment_term_id
        lc_type = lc.lc_type or term.lc_type
        usance_term = lc_type == 'usance' and term.lc_type == 'usance'
        return {
            'btb_lc_number': lc.lc_number,
            'btb_lc_date': lc.lc_date,
            'lc_type': lc_type,
            'tenor_days': lc.tenor_days or (usance_term and term.lc_tenor_days) or 0,
            'tenor_basis': (lc.lc_type and lc.tenor_basis) or (usance_term and term.lc_tenor_basis) or 'acceptance',
            'lc_opening_bank_id': (lc.opening_bank_id or first.lc_opening_bank_id).id,
            'lc_advising_bank_id': (lc.advising_bank_id or first.lc_advising_bank_id).id,
            'lc_expiry_date': lc.expiry_date or first.lc_expiry_date,
            'lc_tolerance': lc.tolerance or first.lc_tolerance,
            'btb_lc_amount': lc.amount,
        }

    def _lc_values(self):
        return {
            'lc_number': self.btb_lc_number,
            'lc_date': self.btb_lc_date,
            'lc_type': self.lc_type,
            'tenor_days': self.tenor_days,
            'tenor_basis': self.tenor_basis or 'acceptance',
            'opening_bank_id': self.lc_opening_bank_id.id,
            'advising_bank_id': self.lc_advising_bank_id.id,
            'expiry_date': self.lc_expiry_date,
            'tolerance': self.lc_tolerance,
            'amount': self.btb_lc_amount,
        }

    def action_apply(self):
        self.ensure_one()
        ExportLc = self.env['sale.export.lc']
        orders = self._lc_orders(self.order_ids)
        orders._check_btb_lc_orders()
        # an LC of this buyer with the same number: the orders join it
        same = ExportLc._same_number(self.btb_lc_number, orders.partner_id.commercial_partner_id, orders.company_id)
        lc = ExportLc._open_for(orders | same.order_ids)
        lc.write(self._lc_values())
        orders = lc._active_orders().with_env(self.env)
        self._write_orders(orders)
        body = Markup("%s") % self.env._(
            "Back-to-back LC %(number)s dated %(date)s recorded on %(orders)s.",
            number=self.btb_lc_number, date=format_date(self.env, self.btb_lc_date),
            orders=', '.join(orders.mapped('name')))
        if lc_copy := self.lc_attachment_ids[:1]:
            # the copies are posted below
            lc.with_context(deemed_no_file_copy=True).write({'lc_file': lc_copy.raw, 'lc_filename': lc_copy.name})
        for record in [lc, *orders, *orders.master_pi_id]:
            record.message_post(body=body, attachment_ids=self._copy_lc_attachments(record).ids)
        return {'type': 'ir.actions.act_window_close'}

    def _write_orders(self, orders):
        """The LC on the orders' own fields too"""
        orders.write({
            'btb_lc_number': self.btb_lc_number,
            'btb_lc_date': self.btb_lc_date,
            'lc_opening_bank_id': self.lc_opening_bank_id.id,
            'lc_expiry_date': self.lc_expiry_date,
            'btb_lc_amount': self.btb_lc_amount,
        })
        if lc_copy := self.lc_attachment_ids[:1]:
            # the LC copy of a deemed export: its Upload LC activity done
            orders.with_context(deemed_no_file_copy=True).write(
                {'btb_lc_file': lc_copy.raw, 'btb_lc_filename': lc_copy.name})

    def _copy_lc_attachments(self, record):
        """A copy of the uploaded LC documents attached to the record. Created, not copied:
        Documents does not file a copied attachment (its `copy` sets `no_document`)."""
        return self.env['ir.attachment'].create([{
            'name': attachment.name,
            'raw': attachment.raw,
            'mimetype': attachment.mimetype,
            'res_model': record._name,
            'res_id': record.id,
        } for attachment in self.lc_attachment_ids])
