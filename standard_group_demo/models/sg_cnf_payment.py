from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class StockPicking(models.Model):
    """The C&F agent of an import, paid as its trucks are (sg_transport.py): from the transfer into
    stock, a vendor bill that is a landed cost of the shipment"""
    _inherit = 'stock.picking'

    sg_cnf_state = fields.Selection(
        [('to_bill', 'To Bill'), ('to_pay', 'To Pay'), ('paid', 'Paid')], compute='_compute_sg_cnf_state')
    sg_cnf_bill_count = fields.Integer(compute='_compute_sg_cnf_state')

    def _sg_shipments(self):
        """The Shipment on Board receipts that brought the goods of this transfer: they value them"""
        ship = self.env.ref('standard_group_demo.pkg_picking_type_import_ship', raise_if_not_found=False)
        return self._sg_upstream_moves().filtered(
            lambda m: m.state == 'done' and m.is_in and m.picking_id.picking_type_id == ship).picking_id

    def _sg_cnf_bills(self):
        """The C&F Clearing bills of these shipments, found by their landed cost: one entered by hand
        counts too, the agent is not paid twice"""
        service = self.env.ref('standard_group_demo.pkg_product_cnf_clearing', raise_if_not_found=False)
        if not service or not self.ids:
            return self.env['account.move']
        return self.env['stock.landed.cost'].search([
            ('picking_ids', 'in', self.ids),
            ('state', '!=', 'cancel'),
            ('vendor_bill_id.move_type', '=', 'in_invoice'),
            ('cost_lines.product_id', 'in', service.product_variant_ids.ids),
        ]).vendor_bill_id

    @api.depends('state', 'location_dest_id', 'move_ids.move_orig_ids')
    def _compute_sg_cnf_state(self):
        for picking in self:
            shipments = picking.sudo()._sg_shipments() if picking._sg_in_stock() else picking.browse()
            bills = shipments.sudo()._sg_cnf_bills()
            if any(not shipment._sg_cnf_bills() for shipment in shipments):
                picking.sg_cnf_state = 'to_bill'
            elif bills._sg_cnf_open():
                picking.sg_cnf_state = 'to_pay'
            else:
                picking.sg_cnf_state = 'paid' if bills.filtered(lambda b: b.state == 'posted') else False
            picking.sg_cnf_bill_count = len(bills)

    def action_sg_pay_cnf(self):
        """Pay C&F Agent, on the transfer into stock: the agent and the amount of the shipment not
        billed yet, else the payment of its open bill"""
        self.ensure_one()
        if not self._sg_in_stock():
            raise UserError(self.env._("The C&F agent is paid once the goods are in stock."))
        shipments = self.sudo()._sg_shipments()
        if any(not shipment._sg_cnf_bills() for shipment in shipments):
            wizard = self.env['sg.cnf.bill.wizard'].create({
                'picking_id': self.id,
                'partner_id': self.sudo()._sg_import_order().sg_cf_agent_id.id,
            })
            return {
                'type': 'ir.actions.act_window',
                'name': self.env._("Pay C&F Agent"),
                'res_model': wizard._name,
                'res_id': wizard.id,
                'view_mode': 'form',
                'target': 'new',
            }
        bills = shipments._sg_cnf_bills().sudo(False)._sg_cnf_open()
        if not bills:
            raise UserError(self.env._("No C&F agent to pay on %s.", self.name))
        if drafts := bills.filtered(lambda b: b.state == 'draft'):
            return drafts._get_records_action(name=self.env._("C&F Bills"))  # reset to draft: post it first
        return bills.action_register_payment()

    def action_sg_view_cnf_bills(self):
        self.ensure_one()
        return self.sudo()._sg_shipments()._sg_cnf_bills().sudo(False)._get_records_action(name=self.env._("C&F Bills"))


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _sg_cnf_open(self):
        """The bills still to post or to pay"""
        return self.filtered(lambda b: b.state == 'draft' or (
            b.state == 'posted' and b.payment_state in ('not_paid', 'partial')))


class SgCnfBillWizard(models.TransientModel):
    _name = 'sg.cnf.bill.wizard'
    _description = 'Pay C&F Agent'

    picking_id = fields.Many2one('stock.picking', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='picking_id.company_id')
    currency_id = fields.Many2one(related='company_id.currency_id')
    bill_date = fields.Date(required=True, default=fields.Date.context_today)
    partner_id = fields.Many2one('res.partner', string='C&F Agent',
                                 domain=lambda self: self.env['purchase.order']._sg_cf_agent_domain())
    amount = fields.Monetary(string='Amount', help="What the agent bills for clearing the shipment: its bill, "
                                                   "and a landed cost on the goods")

    def _create_bill(self):
        """The agent's vendor bill, posted; a landed cost (validated) of the shipments not billed yet,
        spread over their goods as C&F Clearing says (by quantity)"""
        self.ensure_one()
        if not self.picking_id._sg_in_stock():
            raise UserError(self.env._("The C&F agent is paid once the goods are in stock."))
        shipments = self.picking_id.sudo()._sg_shipments().filtered(lambda s: not s._sg_cnf_bills())
        if not shipments:
            raise UserError(self.env._("The C&F agent of %s is billed already.", self.picking_id.name))
        if not self.partner_id or self.currency_id.compare_amounts(self.amount, 0) <= 0:
            raise UserError(self.env._("Give the C&F agent and the amount."))
        service = self.env.ref('standard_group_demo.pkg_product_cnf_clearing').product_variant_id
        order = self.picking_id.sudo()._sg_import_order()
        reference = ', '.join(filter(None, [order.name, *shipments.mapped('name')]))
        bill = self.env['account.move'].with_company(self.company_id).create({
            'move_type': 'in_invoice',
            'partner_id': self.partner_id.id,
            'invoice_date': self.bill_date,
            'currency_id': self.currency_id.id,
            'invoice_origin': order.name or self.picking_id.name,
            'invoice_line_ids': [Command.create({
                'product_id': service.id,
                'name': self.env._("C&F clearing, %s", reference),
                'quantity': 1,
                'price_unit': self.amount,
                'tax_ids': [Command.clear()],  # the amount is what the agent gets
                'is_landed_costs_line': True,
            })],
        })
        bill.action_post()
        # sudo: billing the agent needs no inventory manager
        cost = self.env['stock.landed.cost'].sudo().browse(bill.sudo().button_create_landed_costs()['res_id'])
        cost.write({'picking_ids': [Command.set(shipments.ids)], 'date': self.bill_date})
        cost.button_validate()
        body = self.env._(
            "C&F agent billed: %(agent)s, %(amount)s, bill %(bill)s, landed cost %(cost)s.",
            agent=self.partner_id.display_name, amount=bill.currency_id.format(bill.amount_total),
            bill=bill.name, cost=cost.name)
        for record in (self.picking_id, order):
            if record:
                record.sudo().message_post(body=body)
        return bill

    def action_bill_and_pay(self):
        """The bill made, then Odoo's payment dialog for it (journal, date, amount)"""
        return self._create_bill().action_register_payment()

    def action_bill(self):
        return self._create_bill()._get_records_action(name=self.env._("C&F Bills"))
