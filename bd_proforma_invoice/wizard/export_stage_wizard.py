from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import float_compare, float_is_zero, format_date


class SaleExportStageWizard(models.TransientModel):
    """The buyer's answer to the documents sent: accepted (with its date), or an amendment asked:
    on the documents, or on the quantities (what the buyer received, line by line; the shortage
    credited by a draft credit note)"""
    _name = 'sale.export.stage.wizard'
    _description = "Buyer's Answer to the Export Documents"

    lc_id = fields.Many2one('sale.export.lc', string="Export LC", required=True, ondelete='cascade')
    mode = fields.Selection([('accepted', "Accepted"), ('amendment', "Amendment Requested")], required=True)
    acceptance_date = fields.Date(default=fields.Date.context_today)
    amendment_type = fields.Selection(
        [('documents', "Documents"), ('quantity', "Quantity mismatch")],
        string="Amendment of", default='documents',
        help="Documents: something to correct in the documents. Quantity mismatch: the buyer "
             "received less than delivered (enter what it received, line by line).")
    reason = fields.Text(string="What to Amend")
    line_ids = fields.One2many('sale.export.stage.wizard.line', 'wizard_id', string="Received Quantities",
                               compute='_compute_line_ids', store=True, readonly=False)
    create_credit_note = fields.Boolean(
        string="Credit Note for the Shortage", default=True,
        help="A draft credit note of the quantities short received, at the order's prices")

    @api.depends('lc_id', 'mode', 'amendment_type')
    def _compute_line_ids(self):
        for wizard in self:
            if wizard.mode != 'amendment' or wizard.amendment_type != 'quantity':
                wizard.line_ids = [Command.clear()]
                continue
            wizard.line_ids = [Command.clear()] + [Command.create({
                'sale_line_id': line.id,
                'received_qty': line.buyer_received_qty if line.order_id.buyer_qty_recorded else line.qty_delivered,
            }) for order in wizard.lc_id._active_orders() for line in order._export_goods_lines()]

    def action_apply(self):
        self.ensure_one()
        lc = self.lc_id
        if self.mode == 'accepted':
            lc.write({'export_stage': 'accepted', 'acceptance_date': self.acceptance_date,
                      'amendment_reason': False})
            body = self.env._("The buyer accepted the documents on %s.", format_date(self.env, self.acceptance_date))
            if lc.maturity_date:
                body += ' ' + self.env._("Maturity date: %s.", format_date(self.env, lc.maturity_date))
        elif self.amendment_type == 'quantity':
            return self._apply_quantity_mismatch()
        else:
            lc.write({'export_stage': 'amendment', 'amendment_reason': self.reason})
            body = Markup('%s<br/>%s') % (self.env._("The buyer asks for an amendment:"), self.reason or '')
        lc.message_post(body=body)
        return {'type': 'ir.actions.act_window_close'}

    def _apply_quantity_mismatch(self):
        """Record what the buyer received; the shortage in the amendment and, if asked, in a
        draft credit note per order"""
        lc = self.lc_id
        shortages, texts = {}, []
        digits = self.env['decimal.precision'].precision_get('Product Unit')
        for wline in self.line_ids:
            line = wline.sale_line_id
            if float_compare(wline.received_qty, 0.0, precision_digits=digits) < 0:
                raise UserError(self.env._("%s: the received quantity cannot be negative.", line.product_id.display_name))
            if float_compare(wline.received_qty, line.qty_delivered, precision_digits=digits) > 0:
                raise UserError(self.env._(
                    "%(product)s: received %(received)s, more than the %(delivered)s delivered.",
                    product=line.product_id.display_name, received=wline.received_qty, delivered=line.qty_delivered))
            short = line.qty_delivered - wline.received_qty
            if not float_is_zero(short, precision_digits=digits):
                shortages[line] = short
                texts.append(self.env._(
                    "%(order)s, %(product)s: delivered %(delivered)s, received %(received)s, short %(short)s %(uom)s",
                    order=line.order_id.name, product=line.product_id.display_name, delivered=line.qty_delivered,
                    received=wline.received_qty, short=short, uom=line.product_uom_id.name))
        if not shortages:
            raise UserError(self.env._("The buyer received every delivered quantity: use Buyer Accepted instead."))
        for wline in self.line_ids:
            wline.sale_line_id.buyer_received_qty = wline.received_qty
        reason = '\n'.join(texts + ([self.reason] if self.reason else []))
        lc.write({'export_stage': 'amendment', 'amendment_reason': reason})
        orders = self.line_ids.sale_line_id.order_id
        orders.buyer_qty_recorded = True
        credit_notes = self.env['account.move']
        for order in orders:
            short = {line: qty for line, qty in shortages.items() if line.order_id == order}
            if short and self.create_credit_note:
                credit_notes |= order._create_shortage_credit_note(short)
        body = Markup('%s<ul>%s</ul>') % (
            self.env._("The buyer reports a quantity mismatch:"),
            Markup('').join(Markup('<li>%s</li>') % text for text in texts))
        if self.reason:
            body += Markup('<p>%s</p>') % self.reason
        for credit_note in credit_notes:
            body += Markup('<p>%s</p>') % self.env._(
                "Draft credit note for the shortage: %s. Post it, then send the documents again.",
                credit_note._get_html_link(title=credit_note.ref))
        lc.message_post(body=body)
        if credit_notes:
            return lc.action_view_shortage_credit_notes()
        return {'type': 'ir.actions.act_window_close'}


class SaleExportStageWizardLine(models.TransientModel):
    _name = 'sale.export.stage.wizard.line'
    _description = "Quantity Received by the Buyer"

    wizard_id = fields.Many2one('sale.export.stage.wizard', required=True, ondelete='cascade')
    sale_line_id = fields.Many2one('sale.order.line', required=True, ondelete='cascade')
    order_id = fields.Many2one(related='sale_line_id.order_id')
    product_id = fields.Many2one(related='sale_line_id.product_id')
    product_uom_id = fields.Many2one(related='sale_line_id.product_uom_id', string="Unit")
    delivered_qty = fields.Float(related='sale_line_id.qty_delivered', string="Delivered")
    received_qty = fields.Float(string="Received", digits='Product Unit')
    short_qty = fields.Float(string="Short", digits='Product Unit', compute='_compute_short_qty')

    @api.depends('delivered_qty', 'received_qty')
    def _compute_short_qty(self):
        for line in self:
            line.short_qty = line.delivered_qty - line.received_qty
