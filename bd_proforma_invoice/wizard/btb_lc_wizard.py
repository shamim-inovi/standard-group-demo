from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date


class BtbLcWizard(models.TransientModel):
    """Record the back-to-back LC the customer opened on several sales orders at once"""
    _name = 'sale.btb.lc.wizard'
    _description = "Record Back-to-Back LC"

    order_ids = fields.Many2many('sale.order', string="Sales Orders", required=True)
    partner_id = fields.Many2one('res.partner', compute='_compute_partner_id')
    currency_id = fields.Many2one('res.currency', compute='_compute_partner_id')
    amount_total = fields.Monetary(string="Orders Total", compute='_compute_partner_id')
    btb_lc_number = fields.Char(string="Back-to-Back LC No", required=True)
    btb_lc_date = fields.Date(string="LC Date", required=True)
    lc_opening_bank_id = fields.Many2one('res.partner.bank', string="LC Opening Bank",
                                         domain="[('partner_id', '=', partner_id)]")
    lc_expiry_date = fields.Date(string="LC Expiry Date")
    btb_lc_amount = fields.Monetary(string="LC Value", help="The LC's value: checked against the orders' total")
    amount_note = fields.Char(compute='_compute_amount_note')
    lc_attachment_ids = fields.Many2many(
        'ir.attachment', 'sale_btb_lc_wizard_attachment_rel', 'wizard_id', 'attachment_id',
        string="LC Documents",
        help="The LC copy (and its amendments): a copy goes on each order (its chatter, and its "
             "Documents folder when Order Document Folders is installed) and on its Master PI")

    @api.depends('order_ids')
    def _compute_partner_id(self):
        for wizard in self:
            wizard.partner_id = wizard.order_ids.partner_id.commercial_partner_id[:1]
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
            orders._check_btb_lc_orders()
            first = orders.sorted(lambda o: (o.date_order, o.id))[:1]
            res.update({
                'order_ids': [fields.Command.set(orders.ids)],
                'btb_lc_number': first.btb_lc_number,
                'btb_lc_date': first.btb_lc_date,
                'lc_opening_bank_id': first.lc_opening_bank_id.id,
                'lc_expiry_date': first.lc_expiry_date,
                'btb_lc_amount': first.btb_lc_amount,
            })
        return res

    def action_apply(self):
        self.ensure_one()
        self.order_ids._check_btb_lc_orders()
        self.order_ids.write({
            'btb_lc_number': self.btb_lc_number,
            'btb_lc_date': self.btb_lc_date,
            'lc_opening_bank_id': self.lc_opening_bank_id.id,
            'lc_expiry_date': self.lc_expiry_date,
            'btb_lc_amount': self.btb_lc_amount,
        })
        body = Markup("%s") % self.env._(
            "Back-to-back LC %(number)s dated %(date)s recorded on %(orders)s.",
            number=self.btb_lc_number, date=format_date(self.env, self.btb_lc_date),
            orders=', '.join(self.order_ids.mapped('name')))
        if lc_copy := self.lc_attachment_ids[:1]:
            # the LC copy of a deemed export: its Upload LC activity done (the copies posted below)
            self.order_ids.with_context(deemed_no_file_copy=True).write({'btb_lc_file': lc_copy.raw, 'btb_lc_filename': lc_copy.name})
        for record in [*self.order_ids, *self.order_ids.master_pi_id]:
            record.message_post(body=body, attachment_ids=self._copy_lc_attachments(record).ids)
        return {'type': 'ir.actions.act_window_close'}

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
