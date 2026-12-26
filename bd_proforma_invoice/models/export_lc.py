from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command


class SaleExportLc(models.Model):
    """The export (back-to-back) LC a customer opens against a PI: one record per LC, for one
    order (its own PI) or several (a Master PI). It is opened before the LC arrives, without a
    number: the goods are often delivered first."""
    _name = 'sale.export.lc'
    _description = "Export LC"
    _inherit = ['mail.thread', 'mail.activity.mixin', 'deemed.document.activity.mixin']
    _order = 'id desc'
    _rec_name = 'lc_number'
    _rec_names_search = ['lc_number', 'order_ids.name', 'master_pi_id.pi_number']

    lc_number = fields.Char(string="LC Number", copy=False, tracking=True, index='btree_not_null',
                            help="Empty until the LC arrives (Record Back-to-Back LC)")
    lc_type = fields.Selection([('sight', "At sight"), ('usance', "Deferred / usance")], string="LC Type", tracking=True)
    tenor_days = fields.Integer(string="Tenor (days)")
    tenor_basis = fields.Selection(
        [('acceptance', "From the date of acceptance"),
         ('delivery', "From the delivery date"),
         ('challan', "From the delivery challan date")],
        string="Tenor Basis", default='acceptance')
    lc_date = fields.Date(string="LC Date", copy=False, tracking=True)
    amount = fields.Monetary(string="LC Value", copy=False, tracking=True)
    opening_bank_id = fields.Many2one('res.partner.bank', string="Opening Bank",
                                      domain="[('partner_id', '=', partner_id)]",
                                      help="The buyer's bank, which opens the LC")
    advising_bank_id = fields.Many2one('res.partner.bank', string="Advising Bank",
                                       domain="[('partner_id', '=', company_partner_id)]",
                                       help="The company's bank, where the LC is advised")
    expiry_date = fields.Date(string="Expiry Date", copy=False, tracking=True)
    tolerance = fields.Float(string="Tolerance (%)", digits=(16, 2),
                             help="More or less in quantity and value")
    lc_file = fields.Binary(string="LC Copy", attachment=True, copy=False)
    lc_filename = fields.Char(copy=False)

    order_ids = fields.One2many('sale.order', 'export_lc_id', string="Sales Orders")
    order_count = fields.Integer(compute='_compute_order_values')
    order_names = fields.Char(string="Orders", compute='_compute_order_values')
    amount_total = fields.Monetary(string="Orders Total", compute='_compute_order_values')
    pi_count = fields.Integer(compute='_compute_linked_counts')
    delivery_count = fields.Integer(compute='_compute_linked_counts')
    invoice_count = fields.Integer(compute='_compute_linked_counts')
    # what the orders share: taken from them, kept when none is left
    partner_id = fields.Many2one('res.partner', string="Buyer", compute='_compute_from_orders', store=True,
                                 readonly=True, index=True)
    company_id = fields.Many2one('res.company', compute='_compute_from_orders', store=True, readonly=True, index=True)
    currency_id = fields.Many2one('res.currency', compute='_compute_from_orders', store=True, readonly=True)
    master_pi_id = fields.Many2one('sale.master.pi', string="Master PI", compute='_compute_from_orders', store=True,
                                   readonly=True, index='btree_not_null')
    company_partner_id = fields.Many2one(related='company_id.partner_id', string="Company Partner")
    user_id = fields.Many2one('res.users', string="Salesperson", tracking=True)

    lc_received = fields.Boolean(string="LC Received", compute='_compute_lc_received', store=True,
                                 help="Its number or its copy is recorded")
    goods_delivered = fields.Boolean(string="Goods Delivered", compute='_compute_goods_delivered', store=True,
                                     help="Some goods of its orders are delivered")

    @api.depends('order_ids.name', 'order_ids.amount_total', 'order_ids.state')
    def _compute_order_values(self):
        for lc in self:
            orders = lc.sudo().order_ids
            lc.order_count = len(orders)
            lc.order_names = ', '.join(orders.sorted('id').mapped('name'))
            lc.amount_total = sum(lc._active_orders().mapped('amount_total'))

    @api.depends('order_ids.picking_ids', 'order_ids.invoice_ids', 'order_ids.pi_version_ids', 'master_pi_id')
    def _compute_linked_counts(self):
        for lc in self:
            lc.pi_count = len(lc.sudo().order_ids.master_pi_id) or len(lc.sudo().order_ids.pi_version_ids)
            lc.delivery_count = len(lc._deliveries())
            lc.invoice_count = len(lc._invoices())

    @api.depends('order_ids.partner_id.commercial_partner_id', 'order_ids.company_id', 'order_ids.currency_id',
                 'order_ids.master_pi_id')
    def _compute_from_orders(self):
        for lc in self:
            orders = lc.order_ids
            first = lc._first_order()
            lc.partner_id = first.partner_id.commercial_partner_id or lc.partner_id
            lc.company_id = first.company_id or lc.company_id
            lc.currency_id = first.currency_id or lc.currency_id
            lc.master_pi_id = orders.master_pi_id.sorted('id')[:1]

    @api.depends('lc_number', 'lc_file')
    def _compute_lc_received(self):
        for lc in self:
            lc.lc_received = bool(lc.lc_number or lc.lc_file)

    @api.depends('order_ids.delivered_percent')
    def _compute_goods_delivered(self):
        for lc in self:
            lc.goods_delivered = any(order.delivered_percent > 0 for order in lc.order_ids)

    @api.depends('lc_number', 'master_pi_id.pi_number', 'order_ids.name')
    def _compute_display_name(self):
        for lc in self:
            lc.display_name = lc.lc_number or self.env._(
                "LC not received (%s)", lc.master_pi_id.pi_number or lc.sudo().order_names or self.env._("no order"))

    @api.onchange('lc_number')
    def _onchange_lc_number(self):
        """The LC typed on its form: what is still empty as the PI of the first order asks for it,
        as in Record Back-to-Back LC"""
        orders = self._origin._active_orders()
        if not self.lc_number or self._origin.lc_number or not orders:
            return
        defaults = self.env['sale.btb.lc.wizard']._lc_defaults(orders)
        for name, default in {'lc_type': 'lc_type', 'opening_bank_id': 'lc_opening_bank_id',
                              'advising_bank_id': 'lc_advising_bank_id', 'expiry_date': 'lc_expiry_date',
                              'tolerance': 'lc_tolerance'}.items():
            if not self[name] and defaults[default]:
                self[name] = defaults[default]
                if name == 'lc_type':
                    self.tenor_days, self.tenor_basis = defaults['tenor_days'], defaults['tenor_basis']

    @api.constrains('lc_number', 'partner_id', 'company_id')
    def _check_lc_number(self):
        for lc in self:
            if other := lc._same_number(lc.lc_number, lc.partner_id, lc.company_id) - lc:
                raise ValidationError(self.env._(
                    "LC %(number)s of %(buyer)s is recorded already, for %(orders)s. To add an order to it, select the "
                    "order in the list, then Actions > Record Back-to-Back LC with this number.",
                    number=lc.lc_number, buyer=lc.partner_id.display_name, orders=other[:1].order_names))

    @api.model
    def _same_number(self, number, partner, company):
        """The LCs of the buyer with this number (spaces and case aside)"""
        key = self._number_key(number)
        if not key or not partner:
            return self.browse()
        return self.sudo().search([
            ('partner_id', '=', partner.id), ('company_id', '=', company.id), ('lc_number', '!=', False),
        ]).filtered(lambda lc: self._number_key(lc.lc_number) == key).with_env(self.env)

    @api.model
    def _number_key(self, number):
        return ''.join((number or '').split()).upper()

    @api.ondelete(at_uninstall=False)
    def _unlink_only_empty(self):
        for lc in self:
            if not self.env.context.get('export_lc_merged') and not lc._is_empty():
                raise UserError(self.env._(
                    "%s has its details or its documents recorded: it cannot be deleted.", lc.display_name))

    def _is_empty(self):
        """Nothing recorded yet: opened with its orders, waiting for the LC"""
        self.ensure_one()
        lc = self.sudo()
        return not (lc.lc_number or lc.lc_file or lc._is_locked()
                    or lc.env['ir.attachment'].search_count(
                        [('res_model', '=', lc._name), ('res_id', '=', lc.id), ('res_field', '!=', False)], limit=1)
                    or lc.message_ids.filtered(lambda m: m.message_type in ('comment', 'email') or m.attachment_ids))

    def _is_locked(self):
        """Its documents went to the buyer: its orders stay as they are"""
        self.ensure_one()
        return False

    def _active_orders(self):
        return self.sudo().order_ids.filtered(lambda o: o.state != 'cancel').sorted(lambda o: (o.date_order, o.id))

    def _first_order(self):
        return self.order_ids.sorted(lambda o: (o.state == 'cancel', o.date_order, o.id))[:1]

    # ---- opened with its orders ------------------------------------------------------------

    @api.model
    def _orders_together(self, orders):
        """The orders with those that share their LC: of the same Master PI, or under the same LC"""
        orders, before = orders.sudo(), None
        while orders != before:
            before = orders
            orders |= orders.master_pi_id.order_ids.filtered(lambda o: o.state != 'cancel')
            orders |= orders.export_lc_id.order_ids
        return orders

    @api.model
    def _open_for(self, orders):
        """The LC of the orders, all of them: the one some have already (several waiting ones are
        merged), else a new one, waiting for the LC"""
        orders = self._orders_together(orders)
        lcs = orders.export_lc_id.sorted('id')
        received = lcs.filtered('lc_number') or lcs.filtered('lc_received')
        if len({self._number_key(lc.lc_number) for lc in received}) > 1:
            raise UserError(self.env._(
                "These orders have different LCs: %s. The orders of one LC (or of one Master PI) share the same LC.",
                ', '.join('%s (%s)' % (lc.display_name, lc.order_names) for lc in received)))
        lc = (received or lcs)[:1]
        joining = orders - lc.order_ids
        if not joining and lc:
            return lc.with_env(self.env)
        for locked in lcs.filtered(lambda l: l._is_locked()):
            raise UserError(self.env._(
                "The documents of %s are with the buyer: no order can join or leave it.", locked.display_name))
        if not lc:
            first = orders.sorted(lambda o: (o.date_order, o.id))[:1]
            lc = self.sudo().with_context(mail_create_nosubscribe=True).create({
                'user_id': first.user_id.id,
                'order_ids': [Command.set(orders.ids)],
            })
        else:
            others = lcs - lc
            joining.with_context(export_lc_joining=True).export_lc_id = lc
            others._merge_into(lc)
            lc._message_log(body=self.env._("Orders added: %s.", ', '.join(joining.mapped('name'))))
        return lc.with_env(self.env)

    _MERGE_FILES = ('lc_file',)

    def _merge_into(self, target):
        """The LC records of orders now under one LC: their values fill what `target` lacks, their
        files and chatter go to it, then they are deleted"""
        labels = {name: self._fields[name]._description_string(self.env) for name in self._MERGE_FILES}
        for lc in self:
            vals = {}
            for name in lc._merge_fields():
                if lc[name] and not target[name] and name not in ('tenor_basis',):
                    vals[name] = lc[name].id if lc._fields[name].type == 'many2one' else lc[name]
            for name in self._MERGE_FILES:
                filename = name.removesuffix('_file') + '_filename'
                if not lc[name]:
                    continue
                if not target[name]:
                    vals.update({name: lc[name], filename: lc[filename]})
                elif bytes(target[name]) != bytes(lc[name]):
                    # two files for one document: both kept
                    target.message_post(
                        body=self.env._("%(label)s of %(orders)s, before one LC for all the orders.",
                                        label=labels[name], orders=lc.display_name),
                        attachments=[(lc[filename] or labels[name], bytes(lc[name]))],
                        message_type='comment', subtype_xmlid='mail.mt_note')
            if vals:
                target.with_context(deemed_no_file_copy=True).write(vals)
            self.env['ir.attachment'].sudo().search([
                ('res_model', '=', lc._name), ('res_id', '=', lc.id), ('res_field', '=', False),
            ]).write({'res_id': target.id})
            lc.message_change_thread(target)
            lc.with_context(export_lc_merged=True).unlink()

    def _merge_fields(self):
        return [name for name, field in self._fields.items()
                if field.store and not field.compute and field.type in ('char', 'date', 'float', 'integer', 'monetary',
                                                                        'many2one', 'selection', 'text')
                and name not in models.MAGIC_COLUMNS and name not in ('user_id', 'message_main_attachment_id')
                and not name.endswith('_filename')]

    def _drop_when_empty(self):
        """The waiting records no order needs any more"""
        for lc in self.sudo().exists():
            if not lc.order_ids.filtered(lambda o: o._needs_export_lc()) and lc._is_empty():
                lc.unlink()

    def _form_action(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Export LC"),
            'res_model': 'sale.export.lc',
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
        }

    def action_view_orders(self):
        self.ensure_one()
        return self._records_action(self.env._("Sales Orders"), self.order_ids)

    def _deliveries(self):
        """The deliveries to the buyer, done or to do"""
        return self.sudo().order_ids.picking_ids.filtered(
            lambda p: p.picking_type_code == 'outgoing' and p.state != 'cancel')

    def _invoices(self):
        """The invoices and credit notes of the orders, the shortage credit notes too"""
        orders = self.sudo().order_ids
        return orders.invoice_ids | orders.shortage_credit_note_ids

    def _records_action(self, name, records, views='list,form'):
        action = {
            'type': 'ir.actions.act_window',
            'name': name,
            'res_model': records._name,
            'view_mode': views,
            'domain': [('id', 'in', records.ids)],
            'context': {'create': False},
        }
        if len(records) == 1:
            action.update({'view_mode': 'form', 'views': [(False, 'form')], 'res_id': records.id})
        return action

    def action_view_pi(self):
        """The PI the LC is opened against: the Master PI, else the PI versions of its orders"""
        self.ensure_one()
        orders = self.sudo().order_ids
        if orders.master_pi_id:
            return self._records_action(self.env._("Master PI"), orders.master_pi_id)
        return self._records_action(self.env._("PI Versions"), orders.pi_version_ids)

    def action_view_deliveries(self):
        self.ensure_one()
        return self._records_action(self.env._("Deliveries"), self._deliveries())

    def action_view_invoices(self):
        self.ensure_one()
        action = self._records_action(self.env._("Invoices"), self._invoices())
        action['context'] = {'create': False, 'default_move_type': 'out_invoice'}
        return action

    def action_record_lc(self):
        """Record the LC received: its number, date, value, bank, expiry and copy"""
        self.ensure_one()
        orders = self._active_orders().with_env(self.env)
        if not orders:
            raise UserError(self.env._("This LC has no sales order left."))
        return orders.action_record_btb_lc()
