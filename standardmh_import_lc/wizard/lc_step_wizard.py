from odoo import api, fields, models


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
    # Submit to Bank: what goes to the bank, previewed before it is sent
    bank_email = fields.Char(string="Bank's LC Email", help="The bank's LC desk: the application goes there")
    submit_document_ids = fields.Many2many(
        'purchase.import.lc.document', 'purchase_import_lc_step_wizard_document_rel', 'wizard_id', 'document_id',
        string='Attachments', help="The LC's documents sent with the application (remove one to leave it out)")
    preview_subject = fields.Char(string='Subject', compute='_compute_preview')
    preview_body = fields.Html(string='Email', compute='_compute_preview', sanitize=False)

    @api.depends('lc_id', 'step', 'bank_id')
    def _compute_preview(self):
        template = self.env.ref('standardmh_import_lc.mail_template_lc_bank_submission', raise_if_not_found=False)
        for wizard in self:
            lc = wizard.lc_id
            if wizard.step != 'submit' or not lc or not lc.id or not template:
                wizard.preview_subject = wizard.preview_body = False
                continue
            # the email as it will go: rendered with the bank chosen (not saved)
            template = template.sudo().with_context(lc_bank_account=wizard.bank_id.account_number or '')
            wizard.preview_subject = template._render_field('subject', lc.ids)[lc.id]
            wizard.preview_body = template._render_field('body_html', lc.ids)[lc.id]

    @api.onchange('bank_id')
    def _onchange_bank_id(self):
        if self.step == 'submit' and self.bank_id.lc_email:
            self.bank_email = self.bank_id.lc_email

    def action_preview_application(self):
        """The LC application PDF as it goes to the bank (the dialog stays open)"""
        self.ensure_one()
        return self.env.ref('standardmh_import_lc.action_report_lc_application').report_action(self.lc_id, config=False)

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
            if values.get('step') == 'submit':
                bank = self.env['res.partner.bank'].browse(values.get('bank_id')) or lc.bank_id
                values.setdefault('bank_email', bank.lc_email)
                lc._sync_linked_documents()  # the latest company papers, as they will go
                values.setdefault('submit_document_ids', [fields.Command.set(lc._bank_submission_documents().ids)])
        return values

    def action_confirm(self):
        self.ensure_one()
        lc = self.lc_id
        if self.step == 'submit':
            # submitted today: the submission date is the day of the click
            lc._do_submit(self.bank_id, fields.Date.context_today(self), self.bank_email, self.submit_document_ids)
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
