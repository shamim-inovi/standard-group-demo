from datetime import timedelta

from odoo import api, fields, models
from odoo.fields import Command

from .sale_type import SALE_TYPES

EXPORT_STATUSES = [
    ('pending', "Documents Pending"),
    ('ready', "Ready to Send"),
    ('sent', "Sent to Buyer"),
    ('amendment', "Amendment Requested"),
    ('accepted', "Accepted"),
    ('paid', "Paid"),
]


class SaleOrder(models.Model):
    """A deemed export order: its customer PO (an activity asks for it), its deliveries and its
    invoices, each with a Mushok 6.3. The LC, UD and UP, the documents sent to the buyer and their
    status are on its Export LC (sale.export.lc), once for all the orders of the LC."""
    _name = 'sale.order'
    _inherit = ['sale.order', 'deemed.document.activity.mixin']

    sale_type = fields.Selection(
        SALE_TYPES, string="Sale Type", tracking=True,
        compute='_compute_sale_type', store=True, readonly=False, precompute=True,
        help="Deemed Export: a local sale against a back-to-back LC to an exporter (customer PO, "
             "LC, UD, UP and Mushok asked for, documents sent to the buyer for acceptance).")
    customer_po_date = fields.Date(string="Customer PO Date", copy=False)
    customer_po_file = fields.Binary(string="Customer PO", attachment=True, copy=False)
    customer_po_filename = fields.Char(copy=False)
    master_customer_po_file = fields.Binary(related='export_lc_id.customer_po_file', string="Customer PO of the Master PI")
    master_customer_po_filename = fields.Char(related='export_lc_id.customer_po_filename')
    customer_po_problem = fields.Char(compute='_compute_customer_po_problem', store=True,
                                      help="Why the file cannot be merged with the documents")

    # the LC's details, documents and status, read from the Export LC (until 20.0.1.18.0 they were
    # stored here: their columns and files are left in the database as they were)
    btb_lc_number = fields.Char(related='export_lc_id.lc_number', string="Back-to-Back LC No")
    btb_lc_date = fields.Date(related='export_lc_id.lc_date', string="LC Date")
    btb_lc_amount = fields.Monetary(related='export_lc_id.amount', string="LC Value")
    btb_lc_file = fields.Binary(related='export_lc_id.lc_file', string="LC Copy")
    btb_lc_filename = fields.Char(related='export_lc_id.lc_filename')
    ud_file = fields.Binary(related='export_lc_id.ud_file', string="UD Copy")
    ud_filename = fields.Char(related='export_lc_id.ud_filename')
    up_number = fields.Char(related='export_lc_id.up_number', string="UP No")
    up_date = fields.Date(related='export_lc_id.up_date', string="UP Date")
    up_file = fields.Binary(related='export_lc_id.up_file', string="UP Copy")
    up_filename = fields.Char(related='export_lc_id.up_filename')
    export_stage = fields.Selection(related='export_lc_id.export_stage')
    export_status = fields.Selection(related='export_lc_id.export_status', string="Export Status")
    export_sent_date = fields.Date(related='export_lc_id.export_sent_date', string="Documents Sent On")
    amendment_reason = fields.Text(related='export_lc_id.amendment_reason', string="Amendment Asked")
    acceptance_date = fields.Date(related='export_lc_id.acceptance_date', string="Acceptance Date")
    maturity_date = fields.Date(related='export_lc_id.maturity_date', string="Maturity Date")
    export_documents_id = fields.Many2one(related='export_lc_id.export_documents_id', string="Document Set (PDF)")

    buyer_qty_recorded = fields.Boolean(
        string="Buyer's Quantities Recorded", copy=False, readonly=True,
        help="The buyer reported the quantities it received (Amendment Requested > Quantity mismatch)")
    shortage_credit_note_ids = fields.Many2many(
        'account.move', 'sale_order_shortage_credit_note_rel', 'order_id', 'move_id',
        string="Shortage Credit Notes", copy=False, readonly=True,
        help="Credit notes of the quantities delivered but not received by the buyer")

    @api.depends('partner_id')
    def _compute_sale_type(self):
        for order in self:
            order.sale_type = order.partner_id.commercial_partner_id.sale_type or order.sale_type or 'local'

    @api.depends('customer_po_file')
    def _compute_customer_po_problem(self):
        for order in self:
            order.customer_po_problem = order._deemed_file_problem('customer_po_file')

    def _export_invoices(self):
        """The posted invoices; one fully refunded does not count (the order needs a new one)"""
        return self.order_line.invoice_lines.move_id.filtered(
            lambda m: m.move_type == 'out_invoice' and m.state == 'posted' and m.payment_state != 'reversed'
        ).sorted(lambda m: (m.invoice_date, m.id))

    def _export_deliveries(self):
        return self.picking_ids.filtered(
            lambda p: p.state == 'done' and p.picking_type_code == 'outgoing').sorted(lambda p: (p.date_done, p.id))

    def _export_missing_documents(self):
        """What the order lacks before the documents of its LC go to the buyer: a list of texts"""
        self.ensure_one()
        if self.state != 'sale':
            return [self.env._("Confirmation of the order")]
        missing = []
        if self.customer_po_problem:
            missing.append(self.customer_po_problem)
        elif not self.customer_po_file and not self.master_pi_id:
            # the orders of a Master PI: one for all, asked for by the LC
            missing.append(self.env._("Customer PO"))
        if self.delivery_status != 'full':
            missing.append(self.env._("Delivery of the whole order (%s delivered)", self.delivery_progress)
                           if self.delivery_progress else self.env._("Delivery of the whole order"))
        if self.invoice_status != 'invoiced':
            missing.append(self.env._("Invoice of the whole order"))
        missing += [self.env._("Post the shortage credit note %s", move.name or move.ref or '')
                    for move in self.shortage_credit_note_ids if move.state == 'draft']
        return missing

    # ---- activity ------------------------------------------------------------------------

    def _deemed_sync_activities(self):
        """Ask for the customer PO (an Upload Document activity), done when it is uploaded"""
        deadline = fields.Date.context_today(self) + timedelta(days=3)
        for order in self:
            if order.sale_type != 'deemed_export' or order.state == 'cancel' or (
                    order.master_pi_id and not order.customer_po_file):
                # in a Master PI: asked for once, on the Export LC
                order._deemed_cancel()
            elif order.customer_po_file:
                order._deemed_done('customer_po')
            else:
                order._deemed_schedule('customer_po', self.env._("Upload Customer PO"), deadline, order.user_id)

    _DEEMED_TRIGGERS = {'sale_type', 'state', 'customer_po_file', 'master_pi_id'}

    def _deemed_file_labels(self):
        return {'customer_po_file': self.env._("Customer PO")}

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        for order, vals in zip(orders, vals_list):
            if vals.get('customer_po_file'):
                order._deemed_file_copies(self._deemed_file_labels())
        orders.filtered(lambda o: o.sale_type == 'deemed_export')._deemed_sync_activities()
        return orders

    def write(self, vals):
        res = super().write(vals)
        if vals.get('customer_po_file') and not self.env.context.get('deemed_no_file_copy'):
            self._deemed_file_copies(self._deemed_file_labels())
        if self._DEEMED_TRIGGERS & set(vals):
            self.filtered(lambda o: o.sale_type == 'deemed_export' or o.activity_ids.filtered('deemed_doc_key')
                          )._deemed_sync_activities()
            self.sudo().export_lc_id._deemed_sync_activities()
        return res

    # ---- the PI in the documents to the buyer ----------------------------------------------

    def _export_pi_pdf(self):
        """The order's PI: its latest version (the PDF kept), else printed now"""
        self.ensure_one()
        version = self._latest_pi_version()
        if version.attachment_id:
            return bytes(version.attachment_id.raw)
        return self._deemed_render('bd_proforma_invoice.action_report_proforma_invoice_bd', self)

    # ---- quantity mismatch: what the buyer received ----------------------------------------

    def _export_goods_lines(self):
        """The delivered goods of the order (not the delivery charge)"""
        self.ensure_one()
        return self.order_line.filtered(lambda l: not l.display_type and not l.is_delivery and l.qty_delivered)

    def _create_shortage_credit_note(self, shortages):
        """A draft credit note of the quantities delivered but not received by the buyer.
        `shortages`: {sale.order.line: short quantity}. Not linked to the order lines (it would
        make them invoiceable again): linked to the order and to its last invoice instead."""
        self.ensure_one()
        invoice = self._export_invoices()[-1:]
        names = ', '.join(line.product_id.display_name for line in shortages)
        move = self.env['account.move'].with_company(self.company_id).create({
            'move_type': 'out_refund',
            'partner_id': self.partner_invoice_id.id,
            'partner_shipping_id': self.partner_shipping_id.id,
            'currency_id': self.currency_id.id,
            'fiscal_position_id': self.fiscal_position_id.id,
            'invoice_user_id': self.user_id.id,
            'invoice_origin': self.name,
            'reversed_entry_id': invoice.id or False,
            'ref': self.env._("Short received: %(order)s (%(products)s)", order=self.name, products=names),
            'invoice_line_ids': [Command.create({
                'product_id': line.product_id.id,
                'name': self.env._("%(name)s - short received", name=line.name),
                'quantity': qty,
                'product_uom_id': line.product_uom_id.id,
                'price_unit': line.price_unit,
                'discount': line.discount,
                'tax_ids': [Command.set(line.tax_ids.ids)],
            }) for line, qty in shortages.items()],
        })
        self.shortage_credit_note_ids = [Command.link(move.id)]
        return move

    def action_view_shortage_credit_notes(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_move_out_refund_type')
        moves = self.shortage_credit_note_ids
        if len(moves) == 1:
            action.update({'views': [(False, 'form')], 'view_mode': 'form', 'res_id': moves.id})
        else:
            action['domain'] = [('id', 'in', moves.ids)]
        action['context'] = {'default_move_type': 'out_refund'}
        return action
