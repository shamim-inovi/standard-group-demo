from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command

CLAIM_TYPES = [('shortage', 'Shortage'), ('damage', 'Damage'), ('quality', 'Quality')]
OPEN_STATES = ('draft', 'submitted', 'supplier_replied')


class PurchaseSupplierClaim(models.Model):
    """A claim to a supplier for goods short, damaged or failing quality, net of the tolerance"""
    _name = 'purchase.supplier.claim'
    _description = 'Supplier Claim'
    _inherit = ['portal.mixin', 'mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Claim No.', default='New', readonly=True, copy=False, index='trigram')
    purchase_id = fields.Many2one('purchase.order', string='Purchase Order', required=True, index=True,
                                  tracking=True, domain="[('state', '=', 'purchase')]")
    partner_id = fields.Many2one(related='purchase_id.partner_id', store=True, string='Vendor', index=True)
    company_id = fields.Many2one(related='purchase_id.company_id', store=True)
    currency_id = fields.Many2one(related='purchase_id.currency_id', store=True)
    picking_id = fields.Many2one('stock.picking', string='Transfer', index='btree_not_null',
                                 help="The receipt step the claim comes from (gate entry, quality control...)")
    user_id = fields.Many2one('res.users', string='Buyer', default=lambda self: self.env.user, tracking=True)
    date = fields.Date(string='Claim Date', default=fields.Date.context_today, required=True)
    claim_type = fields.Selection(CLAIM_TYPES, string='Type', required=True, default='shortage', tracking=True)
    tolerance = fields.Float(string='Tolerance (%)', compute='_compute_tolerance', store=True, readonly=False,
                             help="A shortage up to this % of the expected quantity is not claimed (from the PO)")
    line_ids = fields.One2many('purchase.supplier.claim.line', 'claim_id', string='Lines', copy=True)
    note = fields.Html(string='Notes')
    attachment_ids = fields.Many2many('ir.attachment', 'purchase_supplier_claim_attachment_rel', 'claim_id',
                                      'attachment_id', string='Photos / Documents')
    amount_total = fields.Monetary(string='Claimed', compute='_compute_amounts', store=True)
    amount_claimable = fields.Monetary(string='Net Claimable', compute='_compute_amounts', store=True,
                                       help="The claimed amount less the quantity within the tolerance")
    state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('supplier_replied', 'Supplier Replied'),
        ('settled', 'Settled'),
        ('rejected', 'Rejected'),
        ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True, copy=False, index=True)
    # the supplier's reply (portal, or recorded by the buyer)
    supplier_response = fields.Selection([
        ('accept', 'Accepted'), ('reject', 'Rejected'), ('propose', 'Proposed an amount'),
    ], string='Supplier Response', tracking=True, copy=False)
    supplier_amount = fields.Monetary(string='Amount Proposed', copy=False, tracking=True)
    supplier_comment = fields.Text(string='Supplier Comment', copy=False)
    supplier_reply_date = fields.Datetime(string='Replied On', copy=False)
    supplier_attachment_ids = fields.Many2many(
        'ir.attachment', 'purchase_supplier_claim_reply_attachment_rel', 'claim_id', 'attachment_id',
        string='Supplier Files', copy=False)
    # settlement
    settlement_type = fields.Selection([
        ('credit_note', 'Credit Note'), ('replacement', 'Replacement'), ('partial', 'Partial (credit note)'),
        ('rejected', 'Rejected'),
    ], string='Settlement', tracking=True, copy=False)
    settled_amount = fields.Monetary(string='Settled Amount', tracking=True, copy=False)
    settlement_date = fields.Date(copy=False)
    settlement_comment = fields.Text(copy=False)
    credit_note_id = fields.Many2one('account.move', string='Credit Note', readonly=True, copy=False)
    replacement_po_id = fields.Many2one('purchase.order', string='Replacement Order', readonly=True, copy=False)
    return_picking_id = fields.Many2one('stock.picking', string='Return', readonly=True, copy=False)

    @api.depends('purchase_id')
    def _compute_tolerance(self):
        for claim in self:
            claim.tolerance = claim.purchase_id.claim_tolerance

    @api.depends('line_ids.amount', 'line_ids.net_amount')
    def _compute_amounts(self):
        for claim in self:
            claim.amount_total = sum(claim.line_ids.mapped('amount'))
            claim.amount_claimable = sum(claim.line_ids.mapped('net_amount'))

    def _compute_access_url(self):
        super()._compute_access_url()
        for claim in self:
            claim.access_url = '/my/claims/%s' % claim.id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('purchase.supplier.claim') or 'New'
        claims = super().create(vals_list)
        for claim in claims:
            claim.purchase_id.message_post(body=Markup(self.env._("Claim %s raised.")) % claim._get_html_link())
        return claims

    def action_preview_portal(self):
        """The claim as the supplier sees it on the portal"""
        self.ensure_one()
        self._portal_ensure_token()
        return {'type': 'ir.actions.act_url', 'url': self.get_portal_url(), 'target': 'self'}

    def _open(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id,
            'view_mode': 'form', 'views': [(False, 'form')], 'target': 'current',
        }

    # ---- creation from a source -------------------------------------------------------

    @api.model
    def _create_claim(self, order, claim_type, lines, picking=False):
        """A draft claim with these lines: dicts of product, lot, qty_expected, qty_received,
        qty_claimed (default expected - received), purchase_line"""
        line_vals = []
        for line in lines:
            product = line['product']
            purchase_line = line.get('purchase_line') or order.order_line.filtered(
                lambda l: l.product_id == product)[:1]
            expected, received = line.get('qty_expected', 0.0), line.get('qty_received', 0.0)
            line_vals.append(Command.create({
                'product_id': product.id,
                'lot_id': line['lot'].id if line.get('lot') else False,
                'purchase_line_id': purchase_line.id,
                'qty_expected': expected,
                'qty_received': received,
                'qty_claimed': line.get('qty_claimed', expected - received),
                'price_unit': self._product_price(purchase_line, product),
                'reason': line.get('reason') or False,
            }))
        return self.create({
            'purchase_id': order.id,
            'picking_id': picking.id if picking else False,
            'claim_type': claim_type,
            'user_id': order.user_id.id or self.env.user.id,
            'line_ids': line_vals,
        })

    @api.model
    def _product_price(self, purchase_line, product):
        """The PO line's net unit price per the product's unit (a reel bought per ton, counted in kg)"""
        if not purchase_line:
            return 0.0
        price = purchase_line.price_unit * (1 - (purchase_line.discount or 0.0) / 100)
        return purchase_line.uom_id._compute_price(price, product.uom_id)

    # ---- workflow ---------------------------------------------------------------------

    def _check_lines(self):
        for claim in self:
            if not claim.line_ids or not any(claim.line_ids.mapped('qty_claimed')):
                raise UserError(self.env._("%s: add the goods claimed first.", claim.name))

    def _buyer_partners(self):
        self.ensure_one()
        return (self.user_id | self.purchase_id.user_id).filtered(lambda u: u.active and not u.share).partner_id

    def _send(self, template_xmlid, partners, report=False):
        """Email a template of the claim to these partners (queued), noted in the chatter"""
        self.ensure_one()
        partners = partners.filtered('email')
        template = self.env.ref(template_xmlid, raise_if_not_found=False)
        if not template or not partners:
            return
        values = {'recipient_ids': [Command.set(partners.ids)]}
        if report:
            pdf = self.env['ir.actions.report'].sudo()._render_qweb_pdf(
                'standardmh_purchase_claim.action_report_supplier_claim', self.ids)[0]
            attachment = self.env['ir.attachment'].sudo().create({
                'name': '%s.pdf' % self.name.replace('/', '-'), 'raw': pdf, 'mimetype': 'application/pdf',
                'res_model': self._name, 'res_id': self.id,
            })
            values['attachment_ids'] = [Command.set(attachment.ids)]
        template.sudo().send_mail(self.id, email_values=values)
        self.message_post(body=Markup(self.env._("Email <b>%(subject)s</b> sent to %(to)s.")) % {
            'subject': template.name, 'to': ', '.join(partners.mapped('name'))})

    def action_submit(self):
        """Sent to the supplier: the claim's PDF by email, the claim on the PO's portal page"""
        self._check_lines()
        for claim in self.filtered(lambda c: c.state == 'draft'):
            claim._portal_ensure_token()
            claim.state = 'submitted'
            vendor = claim.partner_id.commercial_partner_id
            contacts = claim.partner_id if claim.partner_id.email else vendor
            claim._send('standardmh_purchase_claim.mail_template_claim_submitted', contacts, report=True)

    def _register_reply(self, response, amount=0.0, comment=False, files=None, by_portal=False):
        """The supplier's reply (portal, or recorded by the buyer from an email)"""
        self.ensure_one()
        if self.state not in ('submitted', 'supplier_replied'):
            raise UserError(self.env._("%s is not waiting for the supplier's reply.", self.name))
        if by_portal and self.state != 'submitted':
            # two replies at the same time write the same claim: the later one is run again, and stops here
            raise UserError(self.env._("%s is already answered: a claim is answered once.", self.name))
        if response == 'propose' and amount <= 0:
            raise UserError(self.env._("Give the amount proposed."))
        if response == 'reject' and not comment:
            raise UserError(self.env._("Give the reason of the rejection."))
        attachments = self.env['ir.attachment'].sudo()
        for name, data in files or []:
            attachments |= attachments.create({'name': name, 'raw': data, 'res_model': self._name, 'res_id': self.id})
        self.sudo().write({
            'supplier_response': response,
            'supplier_amount': amount if response == 'propose' else
            (self.amount_claimable if response == 'accept' else 0.0),
            'supplier_comment': comment or False,
            'supplier_reply_date': fields.Datetime.now(),
            'supplier_attachment_ids': [Command.link(a.id) for a in attachments],
            'state': 'supplier_replied',
        })
        label = dict(self._fields['supplier_response']._description_selection(self.env))[response]
        self.sudo().message_post(
            body=Markup("%s<br/>%s") % (self.env._("Supplier's reply: %s", label), comment or ''),
            attachment_ids=attachments.ids)
        if by_portal:
            self.sudo()._send('standardmh_purchase_claim.mail_template_claim_replied', self.sudo()._buyer_partners())

    def action_record_reply(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': self.env._("Supplier's Reply"),
            'res_model': 'purchase.supplier.claim.reply', 'view_mode': 'form', 'target': 'new',
            'context': {'default_claim_id': self.id},
        }

    def action_settle(self):
        self.ensure_one()
        if not self.env.user.has_group('purchase.group_purchase_manager'):
            raise UserError(self.env._("Only a purchase manager settles a claim."))
        if self.state not in ('submitted', 'supplier_replied'):
            raise UserError(self.env._("Submit the claim to the supplier first."))
        return {
            'type': 'ir.actions.act_window', 'name': self.env._("Settle Claim"),
            'res_model': 'purchase.supplier.claim.settle', 'view_mode': 'form', 'target': 'new',
            'context': {'default_claim_id': self.id},
        }

    def action_cancel(self):
        self.filtered(lambda c: c.state in OPEN_STATES).state = 'cancelled'

    def action_draft(self):
        self.filtered(lambda c: c.state == 'cancelled').state = 'draft'

    def _credit_note_line_vals(self, line):
        """The account a claim line is credited to: the one its product is expensed to. The hook to
        give another account (or a product and its account) per type of claim"""
        self.ensure_one()
        accounts = line.product_id.product_tmpl_id.with_company(self.company_id)._get_product_accounts()
        return {'account_id': (accounts.get('expense') or accounts.get('stock_input')).id}

    def _settle_credit_note(self, amount):
        """A vendor credit note for the settled amount, on the accounts of `_credit_note_line_vals`,
        linked to the PO's bill"""
        self.ensure_one()
        order = self.purchase_id
        bill = order.invoice_ids.filtered(lambda m: m.move_type == 'in_invoice' and m.state == 'posted')[:1]
        lines = self.line_ids.filtered('net_amount') or self.line_ids
        total = sum(lines.mapped('net_amount')) or 0.0
        invoice_lines = []
        for line in lines:
            share = line.net_amount / total if total else 1.0 / len(lines)
            invoice_lines.append(Command.create({
                **self._credit_note_line_vals(line),
                'name': self.env._("Claim %(claim)s: %(product)s%(lot)s", claim=self.name,
                                   product=line.product_id.display_name,
                                   lot=' (%s)' % line.lot_id.name if line.lot_id else ''),
                'quantity': 1,
                'price_unit': self.currency_id.round(amount * share),
                'tax_ids': [Command.clear()],
            }))
        # rounding: the credit note equals the settled amount
        rounding = self.currency_id.round(amount - sum(c[2]['price_unit'] for c in invoice_lines))
        if invoice_lines and rounding:
            invoice_lines[-1][2]['price_unit'] += rounding
        refund = self.env['account.move'].create({
            'move_type': 'in_refund',
            'partner_id': order.partner_id.id,
            'currency_id': self.currency_id.id,
            'company_id': self.company_id.id,
            'invoice_date': fields.Date.context_today(self),
            'ref': self.env._("Claim %s", self.name),
            'invoice_origin': order.name,
            'reversed_entry_id': bill.id or False,
            'invoice_line_ids': invoice_lines,
        })
        refund.message_post(body=Markup(self.env._("From the claim %s.")) % self._get_html_link())
        return refund

    def _settle_replacement(self, price='zero'):
        """An RFQ to the same supplier for the net claimed quantity, at zero or the PO's price"""
        self.ensure_one()
        order_lines = []
        for line in self.line_ids.filtered('qty_net'):
            purchase_line = line.purchase_line_id
            uom = purchase_line.uom_id or line.product_id.uom_id
            qty = line.product_id.uom_id._compute_quantity(line.qty_net, uom)
            order_lines.append(Command.create({
                'product_id': line.product_id.id,
                'product_qty': qty,
                'uom_id': uom.id,
                'price_unit': purchase_line.price_unit if price == 'order' and purchase_line else 0.0,
                'name': self.env._("Replacement for claim %(claim)s: %(product)s", claim=self.name,
                                   product=line.product_id.display_name),
            }))
        if not order_lines:
            raise UserError(self.env._("Nothing to replace: no quantity above the tolerance."))
        order = self.purchase_id
        replacement = self.env['purchase.order'].create({
            'partner_id': order.partner_id.id,
            'company_id': order.company_id.id,
            'currency_id': order.currency_id.id,
            'picking_type_id': order.picking_type_id.id,
            'origin': '%s, %s' % (order.name, self.name),
            'claim_origin_id': self.id,
            'order_line': order_lines,
        })
        return replacement

    def _settle(self, settlement_type, amount=0.0, comment=False, price='zero'):
        self.ensure_one()
        vals = {'settlement_type': settlement_type, 'settlement_date': fields.Date.context_today(self),
                'settlement_comment': comment or False}
        if settlement_type == 'rejected':
            if not comment:
                raise UserError(self.env._("Give the reason of the rejection."))
            vals.update(state='rejected', settled_amount=0.0)
        elif settlement_type == 'replacement':
            vals.update(state='settled', settled_amount=0.0, replacement_po_id=self._settle_replacement(price).id)
        else:
            if amount <= 0:
                raise UserError(self.env._("Give the settled amount."))
            vals.update(state='settled', settled_amount=amount, credit_note_id=self._settle_credit_note(amount).id)
        self.write(vals)
        self._send('standardmh_purchase_claim.mail_template_claim_settled',
                   self.partner_id if self.partner_id.email else self.partner_id.commercial_partner_id)

    # ---- return of the goods -----------------------------------------------------------

    def action_return_goods(self):
        """The claimed lots sent back to the supplier from where they are (the failure location): a
        vendor return of the receipt, so the stock, the PO's received quantity and the bond license
        follow"""
        self.ensure_one()
        lines = self.line_ids.filtered(lambda l: l.lot_id and l.qty_claimed > 0)
        if not lines:
            raise UserError(self.env._("Only claimed lots can be returned from here."))
        warehouse = self.purchase_id.picking_type_id.warehouse_id
        picking_type = self.purchase_id.picking_type_id.return_picking_type_id or warehouse.out_type_id
        vendor_location = self.partner_id.property_stock_supplier or self.env.ref('stock.stock_location_suppliers')
        Quant = self.env['stock.quant'].sudo()
        moves = []
        source = False
        for line in lines:
            quant = Quant.search([('lot_id', '=', line.lot_id.id), ('quantity', '>', 0),
                                  ('location_id.usage', '=', 'internal')], order='in_date desc', limit=1)
            if not quant:
                raise UserError(self.env._("%s is not in stock.", line.lot_id.name))
            source = source or quant.location_id
            origin_move = self.env['stock.move.line'].sudo().search(
                [('lot_id', '=', line.lot_id.id), ('state', '=', 'done'), ('location_dest_id', '=', quant.location_id.id)],
                order='id desc', limit=1).move_id
            purchase_line = line.purchase_line_id or origin_move.purchase_line_id
            move_vals = {
                'product_id': line.product_id.id,
                'product_uom_qty': min(line.qty_claimed, quant.quantity),
                'uom_id': line.product_id.uom_id.id,
                'location_id': quant.location_id.id,
                'location_dest_id': vendor_location.id,
                'origin_returned_move_id': origin_move.id or False,
                'purchase_line_id': purchase_line.id or False,
                'to_refund': True,
            }
            if 'restrict_lot_id' in self.env['stock.move']._fields:
                move_vals['restrict_lot_id'] = line.lot_id.id
            moves.append(Command.create(move_vals))
        picking = self.env['stock.picking'].create({
            'picking_type_id': picking_type.id,
            'partner_id': self.partner_id.id,
            'origin': self.env._("Return of %s", self.name),
            'location_id': source.id,
            'location_dest_id': vendor_location.id,
            'move_ids': moves,
        })
        picking.action_confirm()
        picking.action_assign()
        for move, line in zip(picking.move_ids, lines):
            if not move.move_line_ids.filtered(lambda ml: ml.lot_id == line.lot_id):
                move.move_line_ids.unlink()
                self.env['stock.move.line'].create({
                    'move_id': move.id, 'picking_id': picking.id, 'product_id': move.product_id.id,
                    'lot_id': line.lot_id.id, 'quantity': move.product_uom_qty,
                    'location_id': move.location_id.id, 'location_dest_id': move.location_dest_id.id,
                })
        self.return_picking_id = picking
        return {'type': 'ir.actions.act_window', 'res_model': 'stock.picking', 'res_id': picking.id,
                'view_mode': 'form', 'views': [(False, 'form')]}

    def _get_report_base_filename(self):
        self.ensure_one()
        return self.name.replace('/', '-')


class PurchaseSupplierClaimLine(models.Model):
    _name = 'purchase.supplier.claim.line'
    _description = 'Supplier Claim Line'
    _order = 'claim_id, id'

    claim_id = fields.Many2one('purchase.supplier.claim', required=True, ondelete='cascade', index=True)
    claim_type = fields.Selection(related='claim_id.claim_type')
    claim_state = fields.Selection(related='claim_id.state', store=True)
    currency_id = fields.Many2one(related='claim_id.currency_id')
    product_id = fields.Many2one('product.product', required=True)
    lot_id = fields.Many2one('stock.lot', string='Lot', domain="[('product_id', '=', product_id)]", index='btree_not_null')
    purchase_line_id = fields.Many2one('purchase.order.line', string='PO Line',
                                       domain="[('order_id', '=', parent.purchase_id)]")
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    qty_expected = fields.Float(string='Expected', digits='Product Unit')
    qty_received = fields.Float(string='Received', digits='Product Unit')
    qty_claimed = fields.Float(string='Claimed', digits='Product Unit')
    qty_tolerance = fields.Float(string='Within Tolerance', digits='Product Unit', compute='_compute_net', store=True)
    qty_net = fields.Float(string='Net Claimable', digits='Product Unit', compute='_compute_net', store=True)
    price_unit = fields.Float(string='Unit Price', digits='Product Price')
    amount = fields.Monetary(compute='_compute_net', store=True)
    net_amount = fields.Monetary(string='Net Amount', compute='_compute_net', store=True)
    reason = fields.Char()
    attachment_ids = fields.Many2many('ir.attachment', 'purchase_supplier_claim_line_attachment_rel', 'line_id',
                                      'attachment_id', string='Photos')

    @api.onchange('product_id')
    def _onchange_product_id(self):
        for line in self.filtered('product_id'):
            order = line.claim_id.purchase_id
            line.purchase_line_id = order.order_line.filtered(lambda l: l.product_id == line.product_id)[:1]
            line.price_unit = self.env['purchase.supplier.claim']._product_price(line.purchase_line_id, line.product_id)

    @api.depends('qty_expected', 'qty_claimed', 'price_unit', 'claim_id.tolerance', 'claim_id.claim_type')
    def _compute_net(self):
        """The tolerance is a % of the expected quantity, for a shortage only: damaged or failed goods
        are claimed in full"""
        for line in self:
            tolerance = line.qty_expected * line.claim_id.tolerance / 100 if line.claim_id.claim_type == 'shortage' else 0.0
            line.qty_tolerance = min(tolerance, line.qty_claimed)
            line.qty_net = max(line.qty_claimed - tolerance, 0.0)
            line.amount = line.qty_claimed * line.price_unit
            line.net_amount = line.qty_net * line.price_unit

    @api.constrains('lot_id', 'claim_id')
    def _check_lot_one_open_claim(self):
        for line in self.filtered('lot_id'):
            if line.claim_id.state not in OPEN_STATES:
                continue
            other = self.search([('lot_id', '=', line.lot_id.id), ('id', '!=', line.id),
                                 ('claim_state', 'in', OPEN_STATES)], limit=1)
            if other:
                raise ValidationError(self.env._("Lot %(lot)s is on the open claim %(claim)s already.",
                                                 lot=line.lot_id.name, claim=other.claim_id.name))
