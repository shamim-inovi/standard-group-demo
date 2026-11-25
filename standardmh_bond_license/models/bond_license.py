from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

EXPIRY_NOTICE_DAYS = 30


class BondLicense(models.Model):
    _name = 'bond.license'
    _description = 'Bond License'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_start desc, id desc'

    name = fields.Char(string='License Number', required=True, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    date_start = fields.Date(string='Valid From', required=True, tracking=True)
    date_end = fields.Date(string='Valid Until', required=True, tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('active', 'Active'),
        ('expired', 'Expired'),
        ('closed', 'Closed'),
    ], default='draft', required=True, tracking=True, copy=False, index=True)
    line_ids = fields.One2many('bond.license.line', 'license_id', string='Licensed Items', copy=True)
    deduction_ids = fields.One2many('bond.license.deduction', 'license_id', string='Deductions')
    notes = fields.Html()
    license_file = fields.Binary(string='License Scan', attachment=True, copy=False)
    license_filename = fields.Char(copy=False)
    expiry_notified = fields.Boolean(copy=False, help="The expiry activity was scheduled")
    deduction_count = fields.Integer(compute='_compute_deduction_count')
    purchase_count = fields.Integer(compute='_compute_purchase_ids')
    purchase_ids = fields.Many2many('purchase.order', compute='_compute_purchase_ids', string='Purchase Orders')

    _name_company_uniq = models.Constraint(
        'unique (name, company_id)', 'A bond license number must be unique per company.')

    @api.constrains('date_start', 'date_end')
    def _check_dates(self):
        for license in self:
            if license.date_end < license.date_start:
                raise ValidationError(self.env._("License %s ends before it starts.", license.name))

    def _compute_deduction_count(self):
        counts = dict(self.env['bond.license.deduction']._read_group(
            [('license_id', 'in', self.ids)], ['license_id'], ['__count']))
        for license in self:
            license.deduction_count = counts.get(license, 0)

    @api.depends('deduction_ids', 'line_ids.product_ids')
    def _compute_purchase_ids(self):
        """The POs deducted, and the confirmed ones of the period with licensed products"""
        for license in self:
            orders = license.deduction_ids.purchase_id
            if license.id:
                orders |= license.line_ids._committed_purchase_lines().order_id
            license.purchase_ids = orders
            license.purchase_count = len(orders)

    # ---- states -------------------------------------------------------------------------

    def action_activate(self):
        for license in self:
            if license.state != 'draft':
                continue
            if not license.line_ids:
                raise UserError(self.env._("Add the licensed items of %s first.", license.name))
            license.state = 'expired' if license.date_end < fields.Date.context_today(license) else 'active'
            license._warn_overlaps()

    def action_close(self):
        self.filtered(lambda l: l.state in ('active', 'expired')).state = 'closed'

    def action_reset_draft(self):
        for license in self:
            if license.deduction_ids.filtered(lambda d: d.type in ('receipt', 'return')):
                raise UserError(self.env._(
                    "License %s has receipts deducted: close it instead.", license.name))
        self.state = 'draft'

    def _warn_overlaps(self):
        """Another active license of the same period covering the same products: the one ending
        first is used, say so in the chatter"""
        for license in self:
            others = self.search([
                ('id', '!=', license.id), ('company_id', '=', license.company_id.id), ('state', '=', 'active'),
                ('date_start', '<=', license.date_end), ('date_end', '>=', license.date_start),
                ('line_ids.product_ids', 'in', license.line_ids.product_ids.ids),
            ])
            if others:
                license.message_post(body=self.env._(
                    "This license overlaps %(others)s for some products: receipts are deducted from "
                    "the license that ends first.", others=", ".join(others.mapped('name'))))

    # ---- catch up -----------------------------------------------------------------------

    def _moves_to_catch_up(self):
        """Done PO receipts and vendor returns of the license's products and period, not
        deducted yet (received before the license was in Odoo or active)"""
        self.ensure_one()
        products = self.line_ids.product_ids
        if not products:
            return self.env['stock.move']
        start = fields.Datetime.to_datetime(self.date_start)
        end = fields.Datetime.to_datetime(self.date_end) + timedelta(days=1)
        moves = self.env['stock.move'].sudo().search([
            ('state', '=', 'done'),
            ('product_id', 'in', products.ids),
            ('company_id', '=', self.company_id.id),
            ('date', '>=', start), ('date', '<', end),
            '|', ('purchase_line_id', '!=', False), ('origin_returned_move_id.purchase_line_id', '!=', False),
        ])
        deducted = self.env['bond.license.deduction'].sudo().search([('move_id', 'in', moves.ids)]).move_id
        # receipts before their returns: a return goes back to its receipt's item
        return (moves - deducted).sorted(lambda m: (m.date, m.id))

    def action_catch_up_receipts(self):
        """Deduct the receipts (and vendor returns) done in the license's period that are not
        deducted yet: once per move"""
        self.ensure_one()
        if self.state not in ('active', 'expired'):
            raise UserError(self.env._("Activate the license first."))
        moves = self._moves_to_catch_up()
        moves._bond_deduct()
        added = self.deduction_ids.filtered(lambda d: d.move_id in moves)
        if added:
            self.message_post(body=self.env._(
                "Caught up %(count)s receipt(s) and return(s) done before: %(pickings)s.",
                count=len(added), pickings=", ".join(sorted(set(added.picking_id.mapped('name'))))))
        message = (self.env._("%s receipt(s) and return(s) deducted.", len(added)) if added
                   else self.env._("Nothing to catch up: every receipt of the period is deducted."))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'type': 'success' if added else 'info', 'message': message,
                       'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'}},
        }

    # ---- smart buttons ------------------------------------------------------------------

    def action_view_deductions(self):
        self.ensure_one()
        action = self.env['ir.actions.actions']._for_xml_id('standardmh_bond_license.action_bond_deduction')
        action['domain'] = [('license_id', '=', self.id)]
        action['context'] = {'search_default_group_line': 1}
        return action

    def action_view_purchases(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Purchase Orders"),
            'res_model': 'purchase.order',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.purchase_ids.ids)],
        }

    def action_print_statement(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Balance Statement"),
            'res_model': 'bond.statement.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_license_id': self.id},
        }

    # ---- activities ---------------------------------------------------------------------

    def _bond_activity(self, summary, note, date_deadline=None):
        for license in self:
            license.sudo().activity_schedule(
                'mail.mail_activity_data_todo', date_deadline=date_deadline or fields.Date.context_today(license),
                summary=summary, note=note, user_id=license.company_id._bond_responsible_user().id)

    @api.model
    def _cron_check_expiry(self):
        """Daily: licenses past their end expire; an activity 30 days before the end"""
        today = fields.Date.context_today(self)
        self.search([('state', '=', 'active'), ('date_end', '<', today)]).write({'state': 'expired'})
        soon = self.search([
            ('state', '=', 'active'), ('expiry_notified', '=', False),
            ('date_end', '<=', today + timedelta(days=EXPIRY_NOTICE_DAYS)),
        ])
        for license in soon:
            license._bond_activity(
                self.env._("Bond license expires soon"),
                self.env._("Bond license %(name)s expires on %(date)s: renew it.",
                           name=license.name, date=license.date_end),
                date_deadline=license.date_end)
        soon.expiry_notified = True
