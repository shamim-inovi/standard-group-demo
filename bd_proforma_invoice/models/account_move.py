from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools.binary import BinaryBytes


class AccountMove(models.Model):
    """The Mushok 6.3 (VAT Tax Invoice, rule 40 of the VAT and SD Rules 2016) of a deemed export
    invoice: uploaded (from the VAT software) or generated here, one per invoice"""
    _name = 'account.move'
    _inherit = ['account.move', 'deemed.document.activity.mixin']

    is_deemed_export = fields.Boolean(compute='_compute_is_deemed_export')
    mushok_number = fields.Char(string="Mushok 6.3 No", copy=False, tracking=True, index='btree_not_null')
    mushok_datetime = fields.Datetime(string="Mushok Issued On", copy=False)
    mushok_vehicle = fields.Char(string="Vehicle Type & No", copy=False,
                                 help="Printed on the Mushok 6.3: the vehicle carrying the goods")
    mushok_file = fields.Binary(string="Mushok 6.3", attachment=True, copy=False)
    mushok_filename = fields.Char(copy=False)
    mushok_problem = fields.Char(compute='_compute_mushok_problem', store=True,
                                 help="Why the file cannot be merged with the documents")

    @api.depends('invoice_line_ids.sale_line_ids.order_id.sale_type')
    def _compute_is_deemed_export(self):
        for move in self:
            move.is_deemed_export = 'deemed_export' in move.invoice_line_ids.sale_line_ids.order_id.mapped('sale_type')

    @api.depends('mushok_file')
    def _compute_mushok_problem(self):
        for move in self:
            move.mushok_problem = move._deemed_file_problem('mushok_file')

    def _deemed_file_labels(self):
        return {'mushok_file': self.env._("Mushok 6.3 of %s", self.name or '')}

    def _deemed_sync_mushok(self):
        for move in self:
            if move.move_type != 'out_invoice' or not move.is_deemed_export or move.state == 'cancel':
                move._deemed_cancel(['mushok'])
            elif move.mushok_file:
                move._deemed_done('mushok')
            elif move.state == 'posted':
                move._deemed_schedule('mushok', self.env._("Upload or Generate Mushok 6.3"),
                                      move.invoice_date or fields.Date.context_today(move),
                                      move.invoice_user_id or move.invoice_line_ids.sale_line_ids.order_id.user_id[:1])

    def _post(self, soft=True):
        posted = super()._post(soft=soft)
        posted._deemed_sync_mushok()
        return posted

    def write(self, vals):
        res = super().write(vals)
        if vals.get('mushok_file') and not self.env.context.get('deemed_no_file_copy'):
            self._deemed_file_copies({'mushok_file': self.env._("Mushok 6.3")})
        if {'mushok_file', 'state'} & set(vals):
            self.filtered(lambda m: m.move_type == 'out_invoice')._deemed_sync_mushok()
        return res

    def _mushok_check(self):
        """The Mushok 6.3 names the seller and the buyer by their BIN: both are mandatory"""
        for move in self:
            missing = []
            if not move.company_id.vat:
                missing.append(self.env._("the company's BIN (%s: Tax ID)", move.company_id.name))
            if not move.commercial_partner_id.vat:
                missing.append(self.env._("the buyer's BIN (%s: Tax ID)", move.commercial_partner_id.name))
            if missing:
                raise UserError(self.env._("Mushok 6.3 of %(invoice)s: set %(missing)s first.",
                                           invoice=move.name, missing=self.env._(" and ").join(missing)))

    def _mushok_deliveries(self):
        """The deliveries of the invoiced goods (done, to the customer)"""
        self.ensure_one()
        return self.invoice_line_ids.sale_line_ids.move_ids.picking_id.filtered(
            lambda p: p.state == 'done' and p.picking_type_code == 'outgoing')

    def action_generate_mushok(self):
        """Give the invoice its Mushok 6.3 number and keep the printed Mushok as its file"""
        for move in self:
            if move.state != 'posted' or move.move_type != 'out_invoice':
                raise UserError(self.env._("Only a posted customer invoice has a Mushok 6.3."))
            move._mushok_check()
            if not move.mushok_vehicle:
                vehicles = move._mushok_deliveries().mapped('bd_vehicle')
                if vehicles := ', '.join(dict.fromkeys(v for v in vehicles if v)):
                    move.mushok_vehicle = vehicles
            if not move.mushok_number:
                move.write({
                    'mushok_number': self.env['ir.sequence'].with_company(move.company_id).next_by_code(
                        'account.move.mushok.bd', sequence_date=move.invoice_date),
                    'mushok_datetime': fields.Datetime.now(),
                })
            content, report_format = self.env['ir.actions.report']._render_qweb_pdf(
                'bd_proforma_invoice.action_report_mushok_63', move.ids)
            name = 'Mushok 6.3 %s.%s' % (move.mushok_number.replace('/', '-'), report_format)
            move.with_context(deemed_no_file_copy=True).write(
                {'mushok_file': BinaryBytes(content, filename=name), 'mushok_filename': name})
            move._deemed_file_copies({'mushok_file': self.env._("Mushok 6.3")},
                                     body=self.env._("Mushok 6.3 %s generated.", move.mushok_number))
        return self.env.ref('bd_proforma_invoice.action_report_mushok_63').report_action(self)

    def _mushok_designation(self):
        """The authorized person's designation: their employee's job title, else their Job
        Position (user form)"""
        self.ensure_one()
        user = self.invoice_user_id or self.env.user
        employee = user.employee_ids[:1] if 'employee_ids' in user._fields else False
        return (employee and employee.job_title) or user.partner_id.function or ''

    def _mushok_label(self, en, bn, block=False):
        """A label of the Mushok 6.3 in the company's Mushok language: Bangla, English or both
        (Bangla first, as on the NBR form; `block`: the English on its own line, for headings)"""
        self.ensure_one()
        language = self.company_id.mushok_language or 'both'
        bangla = Markup('<span class="o_bd_bn">%s</span>') % bn
        if language == 'en':
            return en
        if language == 'bn':
            return bangla
        if block:
            return Markup('%s<br/>%s') % (bangla, en)
        return Markup('%s / %s') % (bangla, en)

    def _mushok_rate(self):
        """Invoice currency to company currency (BDT): the invoice's rate"""
        self.ensure_one()
        if self.currency_id == self.company_id.currency_id or not self.invoice_currency_rate:
            return 1.0
        return 1.0 / self.invoice_currency_rate

    def _mushok_lines(self):
        """The lines of the Mushok 6.3, in the company currency (BDT): description, unit,
        quantity, unit price, value, SD, VAT, total; `*_cur`: in the invoice currency (reference)"""
        self.ensure_one()
        rate = self._mushok_rate()
        company_currency = self.company_id.currency_id
        lines = []
        for line in self.invoice_line_ids.filtered(lambda l: l.display_type == 'product'):
            taxes = line.tax_ids.filtered(lambda t: t.amount_type == 'percent')
            vat = line.price_total - line.price_subtotal
            lines.append({
                'name': line.name or line.product_id.display_name,
                'uom': line.product_uom_id.name,
                'quantity': line.quantity,
                'price_unit': line.price_unit * (1 - (line.discount or 0) / 100) * rate,
                'subtotal': company_currency.round(line.price_subtotal * rate),
                'sd_rate': 0.0,
                'sd_amount': 0.0,
                'vat_rate': sum(taxes.mapped('amount')),
                'vat_amount': company_currency.round(vat * rate),
                'total': company_currency.round(line.price_total * rate),
                'subtotal_cur': line.price_subtotal,
                'total_cur': line.price_total,
            })
        return lines
