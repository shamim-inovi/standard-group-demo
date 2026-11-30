from odoo import api, fields, models
from odoo.exceptions import UserError


class SaleMasterPi(models.Model):
    """One Proforma Invoice for several sales orders of the same customer: the customer opens one
    back-to-back LC against it"""
    _name = 'sale.master.pi'
    _description = "Master Proforma Invoice"
    _inherit = ['mail.thread']
    _order = 'pi_date desc, id desc'
    _rec_name = 'pi_number'

    pi_number = fields.Char(string="PI Number", readonly=True, copy=False, index=True)
    pi_date = fields.Date(string="PI Date", required=True, default=fields.Date.context_today, tracking=True)
    company_id = fields.Many2one('res.company', required=True, readonly=True, default=lambda self: self.env.company)
    partner_id = fields.Many2one('res.partner', string="Customer", required=True, readonly=True, index=True)
    currency_id = fields.Many2one('res.currency', required=True, readonly=True)
    order_ids = fields.One2many('sale.order', 'master_pi_id', string="Sales Orders", readonly=True)
    order_count = fields.Integer(compute='_compute_amounts')
    amount_untaxed = fields.Monetary(compute='_compute_amounts')
    amount_tax = fields.Monetary(compute='_compute_amounts')
    amount_total = fields.Monetary(compute='_compute_amounts', string="Total")
    btb_lc_number = fields.Char(string="Back-to-Back LC No", compute='_compute_btb_lc')
    btb_lc_date = fields.Date(string="LC Date", compute='_compute_btb_lc')
    note = fields.Html(string="Notes", help="Printed under the terms")

    # what the PI report reads (the same names as on the sales order)
    lc_opening_bank_id = fields.Many2one('res.partner.bank', compute='_compute_pi_values')
    lc_advising_bank_id = fields.Many2one('res.partner.bank', compute='_compute_pi_values')
    order_line = fields.Many2many('sale.order.line', compute='_compute_pi_values')
    # the goods of its orders (no section or note), for the Order Lines tab
    line_ids = fields.Many2many('sale.order.line', string="Order Lines", compute='_compute_pi_values')

    @api.depends('order_ids.amount_untaxed', 'order_ids.amount_tax', 'order_ids.amount_total')
    def _compute_amounts(self):
        for pi in self:
            pi.order_count = len(pi.order_ids)
            pi.amount_untaxed = sum(pi.order_ids.mapped('amount_untaxed'))
            pi.amount_tax = sum(pi.order_ids.mapped('amount_tax'))
            pi.amount_total = sum(pi.order_ids.mapped('amount_total'))

    @api.depends('order_ids.btb_lc_number', 'order_ids.btb_lc_date')
    def _compute_btb_lc(self):
        for pi in self:
            numbers = set(pi.order_ids.mapped('btb_lc_number')) - {False}
            pi.btb_lc_number = ', '.join(sorted(numbers)) or False
            dates = set(pi.order_ids.mapped('btb_lc_date')) - {False}
            pi.btb_lc_date = min(dates) if len(dates) == 1 else False

    @api.depends('order_ids')
    def _compute_pi_values(self):
        for pi in self:
            first = pi._first_order()
            pi.lc_opening_bank_id = first.lc_opening_bank_id
            pi.lc_advising_bank_id = first.lc_advising_bank_id
            pi.order_line = pi.order_ids.order_line
            pi.line_ids = pi.order_line.filtered(lambda line: not line.display_type)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('pi_number'):
                company = self.env['res.company'].browse(vals.get('company_id')) or self.env.company
                vals['pi_number'] = self.env['ir.sequence'].with_company(company).next_by_code(
                    'sale.order.proforma.bd', sequence_date=vals.get('pi_date'))
        return super().create(vals_list)

    def _first_order(self):
        return self.order_ids.sorted(lambda o: (o.date_order, o.id))[:1]

    # ---- the PI report --------------------------------------------------------------------

    def _get_pi_header(self):
        """The applicant box's references: the orders' references, joined"""
        self.ensure_one()
        orders = self.order_ids.sorted(lambda o: (o.date_order, o.id))

        def join(values):
            return ', '.join(dict.fromkeys(v for v in values if v)) or False

        return {
            'our_ref': join(orders.mapped('name')),
            'your_ref': join(orders.mapped('client_order_ref')),
            'end_buyer': join(orders.end_buyer_id.mapped('display_name')),
            'style': join(orders.mapped('buyer_order_ref')),
        }

    def _get_pi_line_groups(self):
        """The lines, under a heading per sales order"""
        self.ensure_one()
        groups = []
        for order in self.order_ids.sorted(lambda o: (o.date_order, o.id)):
            title = order.name
            if order.client_order_ref:
                title = self.env._("%(order)s (Your Ref: %(ref)s)", order=order.name, ref=order.client_order_ref)
            groups.append((title, order.order_line))
        return groups

    def _get_pi_terms(self):
        """The first order's terms, with every order's export LC and UD"""
        self.ensure_one()
        orders = self.order_ids.sorted(lambda o: (o.date_order, o.id))
        return orders[:1]._get_pi_terms(orders=orders)

    def action_print(self):
        return self.env.ref('bd_proforma_invoice.action_report_master_pi_bd').report_action(self)

    def action_view_orders(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Sales Orders"),
            'res_model': 'sale.order',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.order_ids.ids)],
        }

    def action_record_lc(self):
        self.ensure_one()
        if not self.order_ids:
            raise UserError(self.env._("This Master PI has no sales order left."))
        return self.order_ids.action_record_btb_lc()
