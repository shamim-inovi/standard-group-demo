from odoo import fields, models


class PurchaseImportLcStepWizard(models.TransientModel):
    """The values a step of the import LC asks for: the bank and the submission date, the LC number
    and its copy, the documents received date, the acceptance date, the payment date"""
    _name = 'purchase.import.lc.step.wizard'
    _description = 'Import LC Step'

    lc_id = fields.Many2one('purchase.import.lc', required=True)
    step = fields.Selection([('submit', 'Submit to Bank'), ('open', 'Opened'), ('docs', 'Documents Received'),
                             ('accept', 'Accept'), ('paid', 'Paid')], required=True)
    company_partner_id = fields.Many2one(related='lc_id.company_id.partner_id')
    bank_id = fields.Many2one('res.partner.bank', string='Issuing Bank',
                              domain="[('partner_id', '=', company_partner_id)]")
    date = fields.Date(default=fields.Date.context_today)
    lc_number = fields.Char(string='LC Number')
    expiry_date = fields.Date(string='Expiry Date')
    lc_copy = fields.Binary(string='LC Copy')
    lc_copy_name = fields.Char()
    note = fields.Text(string='Discrepancies')
    lc_type = fields.Selection(related='lc_id.lc_type')
    tenor_days = fields.Integer(related='lc_id.tenor_days')
    currency_id = fields.Many2one(related='lc_id.currency_id')
    margin_amount = fields.Monetary(related='lc_id.margin_amount')
    remaining_amount = fields.Monetary(compute='_compute_remaining_amount')

    def _compute_remaining_amount(self):
        for wizard in self:
            lc = wizard.lc_id
            # at sight, the margin is already paid at the opening: what the bank pays now
            wizard.remaining_amount = lc.remaining_amount if lc else 0.0

    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        lc = self.env['purchase.import.lc'].browse(values.get('lc_id'))
        if lc:
            values.setdefault('bank_id', lc.bank_id.id)
            values.setdefault('lc_number', lc.lc_number)
            values.setdefault('expiry_date', lc.expiry_date)
        return values

    def action_confirm(self):
        self.ensure_one()
        lc = self.lc_id
        if self.step == 'submit':
            lc._do_submit(self.bank_id, self.date)
        elif self.step == 'open':
            copy = (self.lc_copy_name or 'LC Copy.pdf', self.lc_copy) if self.lc_copy else None
            lc._do_open(self.lc_number, self.date, self.expiry_date, copy)
        elif self.step == 'docs':
            lc._do_docs_received(self.date, self.note)
        elif self.step == 'accept':
            lc._do_accept(self.date)
        elif self.step == 'paid':
            lc._do_paid(self.date, record_payment=True)
        return {'type': 'ir.actions.act_window_close'}
