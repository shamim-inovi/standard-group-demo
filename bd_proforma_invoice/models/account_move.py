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

    @api.depends('invoice_line_ids.sale_line_ids.order_id.sale_type')
    def _compute_is_deemed_export(self):
        for move in self:
            move.is_deemed_export = 'deemed_export' in move.invoice_line_ids.sale_line_ids.order_id.mapped('sale_type')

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

    def action_generate_mushok(self):
        """Give the invoice its Mushok 6.3 number and keep the printed Mushok as its file"""
        for move in self:
            if move.state != 'posted' or move.move_type != 'out_invoice':
                raise UserError(self.env._("Only a posted customer invoice has a Mushok 6.3."))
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

    def _mushok_lines(self):
        """The lines of the Mushok 6.3: description, unit, quantity, unit price, value, SD, VAT"""
        self.ensure_one()
        lines = []
        for line in self.invoice_line_ids.filtered(lambda l: l.display_type == 'product'):
            taxes = line.tax_ids.filtered(lambda t: t.amount_type == 'percent')
            lines.append({
                'name': line.name or line.product_id.display_name,
                'uom': line.product_uom_id.name,
                'quantity': line.quantity,
                'price_unit': line.price_unit * (1 - (line.discount or 0) / 100),
                'subtotal': line.price_subtotal,
                'sd_rate': 0.0,
                'sd_amount': 0.0,
                'vat_rate': sum(taxes.mapped('amount')),
                'vat_amount': line.price_total - line.price_subtotal,
                'total': line.price_total,
            })
        return lines
