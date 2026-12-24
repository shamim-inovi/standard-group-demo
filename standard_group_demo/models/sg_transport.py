from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


def _qty(value):
    """500.0 -> '500', 1234.5 -> '1,234.5'"""
    return '{:,.3f}'.format(value).rstrip('0').rstrip('.')


class SgImportTruck(models.Model):
    _inherit = 'sg.import.truck'

    def _transport_partner_domain(self):
        category = self.env.ref('standard_group_demo.pkg_partner_category_transport', raise_if_not_found=False)
        return [('category_id', 'in', category.ids)] if category else []

    transport_partner_id = fields.Many2one(
        'res.partner', string='Transport Agency', domain=_transport_partner_domain, index='btree_not_null',
        help="Who runs the truck and bills the trip (partners tagged Transport Agency)")
    currency_id = fields.Many2one(related='company_id.currency_id')
    transport_charge = fields.Monetary(
        string='Transport Charge', compute='_compute_transport_charge', store=True, readonly=False,
        help="What the agency is paid for this trip: its bill, and a landed cost on the goods. "
             "Filled with the agency's price of Inbound Transport, when it has one")
    transport_bill_id = fields.Many2one(
        'account.move', string='Transport Bill', readonly=True, copy=False, index='btree_not_null',
        ondelete='restrict')
    transport_state = fields.Selection(
        [('to_bill', 'Not Billed'), ('to_pay', 'To Pay'), ('paid', 'Paid'), ('cancel', 'Bill Cancelled')],
        string='Transport Payment', compute='_compute_transport_state')

    @api.depends('transport_partner_id')
    def _compute_transport_charge(self):
        service = self.env.ref('standard_group_demo.pkg_product_inbound_transport', raise_if_not_found=False)
        for truck in self:
            price = service and truck.transport_partner_id and self.env['product.supplierinfo'].sudo().search([
                ('product_tmpl_id', '=', service.id),
                ('partner_id', 'in', (truck.transport_partner_id | truck.transport_partner_id.commercial_partner_id).ids),
                ('company_id', 'in', (False, truck.company_id.id)),
            ], limit=1)
            if price:
                truck.transport_charge = price.currency_id._convert(
                    price.price, truck.currency_id, truck.company_id, fields.Date.context_today(truck))
            else:
                truck.transport_charge = truck.transport_charge or 0.0

    @api.depends('transport_bill_id.state', 'transport_bill_id.payment_state')
    def _compute_transport_state(self):
        for truck in self:
            bill = truck.sudo().transport_bill_id
            if not bill:
                truck.transport_state = 'to_bill'
            elif bill.state == 'cancel':
                truck.transport_state = 'cancel'
            elif bill.state == 'posted' and bill.payment_state not in ('not_paid', 'partial'):
                truck.transport_state = 'paid'
            else:
                truck.transport_state = 'to_pay'

    @api.constrains('transport_charge')
    def _check_transport_charge(self):
        if any(truck.transport_charge < 0 for truck in self):
            raise UserError(self.env._("The transport charge cannot be negative."))

    def write(self, vals):
        if 'transport_partner_id' in vals or 'transport_charge' in vals:
            for truck in self.filtered('transport_bill_id'):
                if vals.get('transport_partner_id', truck.transport_partner_id.id) != truck.transport_partner_id.id \
                        or truck.currency_id.compare_amounts(
                            vals.get('transport_charge', truck.transport_charge), truck.transport_charge):
                    raise UserError(self.env._("%s: its transport is billed already, correct the vendor bill.", truck.name))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_billed(self):
        if billed := self.filtered('transport_bill_id'):
            raise UserError(self.env._("The transport of %s is billed: the truck cannot be deleted.",
                                       ', '.join(billed.mapped('name'))))


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    sg_transport_state = fields.Selection(
        [('to_bill', 'To Bill'), ('to_pay', 'To Pay'), ('paid', 'Paid')], compute='_compute_sg_transport_state')
    sg_transport_bill_count = fields.Integer(compute='_compute_sg_transport_state')

    def _sg_upstream_moves(self):
        """The transfers' moves and every move their goods came with before"""
        moves = step = self.move_ids
        while step := step.move_orig_ids - moves:
            moves |= step
        return moves

    def _sg_transport_trucks(self):
        """The trucks that brought the goods of this transfer: those of the dispatches before it, at
        its own gate entry (another gate entry: another storage). A truck that never came is not
        paid."""
        pickings = self._sg_upstream_moves().picking_id
        return pickings.filtered(lambda p: p.state == 'done').sg_truck_ids.filtered(
            lambda t: not t.not_arrived and (not t.gate_picking_id or t.gate_picking_id in pickings))

    def _sg_in_stock(self):
        """The last step of a receipt, done: the goods are in the warehouse's stock"""
        self.ensure_one()
        stock = self.picking_type_id.warehouse_id.lot_stock_id
        return self.state == 'done' and self.picking_type_code == 'internal' and bool(stock) \
            and (self.location_dest_id.parent_path or '').startswith(stock.parent_path) \
            and not (self.location_id.parent_path or '').startswith(stock.parent_path)

    @api.depends('state', 'location_dest_id', 'move_ids.move_orig_ids')
    def _compute_sg_transport_state(self):
        for picking in self:
            trucks = picking.sudo()._sg_transport_trucks() if picking._sg_in_stock() else self.env['sg.import.truck']
            states = set(trucks.mapped('transport_state'))
            picking.sg_transport_state = next((s for s in ('to_bill', 'to_pay', 'paid') if s in states), False)
            picking.sg_transport_bill_count = len(trucks.sudo().transport_bill_id)

    def action_sg_pay_transport(self):
        """Pay Transport, on the transfer into stock: the trucks not billed yet shown with their
        agency and charge (one click then bills them), else the payment of their open bills"""
        self.ensure_one()
        if not self._sg_in_stock():
            raise UserError(self.env._("The transport is paid once the goods are in stock."))
        trucks = self._sg_transport_trucks()
        unbilled = trucks.filtered(lambda t: not t.transport_bill_id)
        if unbilled:
            wizard = self.env['sg.transport.bill.wizard'].create({
                'picking_id': self.id,
                'line_ids': [Command.create({
                    'truck_id': truck.id,
                    'partner_id': truck.transport_partner_id.id,
                    'charge': truck.transport_charge,
                }) for truck in unbilled],
            })
            return {
                'type': 'ir.actions.act_window',
                'name': self.env._("Pay Transport"),
                'res_model': wizard._name,
                'res_id': wizard.id,
                'view_mode': 'form',
                'target': 'new',
            }
        bills = trucks.filtered(lambda t: t.transport_state == 'to_pay').transport_bill_id
        if not bills:
            raise UserError(self.env._("No transport to pay on %s.", self.name))
        if drafts := bills.filtered(lambda b: b.state == 'draft'):
            return drafts._get_records_action(name=self.env._("Transport Bills"))  # reset to draft: post it first
        return bills.action_register_payment()

    def action_sg_view_transport_bills(self):
        self.ensure_one()
        return self._sg_transport_trucks().transport_bill_id._get_records_action(name=self.env._("Transport Bills"))


class SgTransportBillWizard(models.TransientModel):
    _name = 'sg.transport.bill.wizard'
    _description = 'Pay Transport'

    picking_id = fields.Many2one('stock.picking', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='picking_id.company_id')
    currency_id = fields.Many2one(related='company_id.currency_id')
    bill_date = fields.Date(required=True, default=fields.Date.context_today)
    line_ids = fields.One2many('sg.transport.bill.wizard.line', 'wizard_id')

    def _create_bills(self):
        """One vendor bill per agency, a line per truck, posted; each a landed cost of the shipment
        (validated), on the receipt that values the goods"""
        self.ensure_one()
        lines = self.line_ids
        if not lines:
            raise UserError(self.env._("No truck to pay."))
        for line in lines:
            if line.truck_id not in self.picking_id._sg_transport_trucks():
                raise UserError(self.env._("%s did not bring these goods.", line.truck_id.name))
            if line.truck_id.transport_bill_id:
                raise UserError(self.env._("%s: its transport is billed already.", line.truck_id.name))
            if not line.partner_id or line.currency_id.compare_amounts(line.charge, 0) <= 0:
                raise UserError(self.env._(
                    "%s: give its transport agency and charge, or remove the truck from the list.", line.truck_id.name))
        service = self.env.ref('standard_group_demo.pkg_product_inbound_transport').product_variant_id
        order = self.picking_id.sudo()._sg_import_order()
        by_agency = defaultdict(lambda: self.env['sg.transport.bill.wizard.line'])
        for line in lines:
            line.truck_id.sudo().write({'transport_partner_id': line.partner_id.id, 'transport_charge': line.charge})
            by_agency[line.partner_id] |= line
        bills = self.env['account.move']
        for agency, agency_lines in by_agency.items():
            bill = self.env['account.move'].with_company(self.company_id).create({
                'move_type': 'in_invoice',
                'partner_id': agency.id,
                'invoice_date': self.bill_date,
                'currency_id': self.currency_id.id,
                'invoice_origin': order.name or self.picking_id.name,
                'invoice_line_ids': [Command.create({
                    'product_id': service.id,
                    'name': line._bill_description(order),
                    'quantity': 1,
                    'price_unit': line.charge,
                    'tax_ids': [Command.clear()],  # the charge is what the agency gets
                    'is_landed_costs_line': True,
                }) for line in agency_lines],
            })
            bill.action_post()
            agency_lines.truck_id.sudo().transport_bill_id = bill
            self._create_landed_cost(bill, agency_lines.truck_id, order)
            bills |= bill
        return bills

    def _create_landed_cost(self, bill, trucks, order):
        """In sudo: billing the transport needs no inventory manager"""
        moves = trucks.sudo().picking_id._sg_upstream_moves()
        receipts = moves.filtered(lambda m: m.state == 'done' and m.is_in).picking_id
        cost = self.env['stock.landed.cost']
        if receipts:
            action = bill.sudo().button_create_landed_costs()
            cost = cost.sudo().browse(action['res_id'])
            cost.write({'picking_ids': [Command.set(receipts.ids)], 'date': self.bill_date})
            cost.button_validate()
        body = self.env._(
            "Transport of %(trucks)s billed: %(agency)s, %(amount)s, bill %(bill)s, landed cost %(cost)s.",
            trucks=', '.join(trucks.mapped('name')), agency=bill.partner_id.display_name,
            amount=bill.currency_id.format(bill.amount_total), bill=bill.name, cost=cost.name or '-')
        for record in (self.picking_id, order):
            if record:
                record.sudo().message_post(body=body)

    def action_bill_and_pay(self):
        """The bills made, then Odoo's payment dialog for them (journal, date, amount)"""
        return self._create_bills().action_register_payment()

    def action_bill(self):
        return self._create_bills()._get_records_action(name=self.env._("Transport Bills"))


class SgTransportBillWizardLine(models.TransientModel):
    _name = 'sg.transport.bill.wizard.line'
    _description = 'Truck to Pay'

    wizard_id = fields.Many2one('sg.transport.bill.wizard', required=True, ondelete='cascade')
    truck_id = fields.Many2one('sg.import.truck', required=True, ondelete='cascade')
    challan_no = fields.Char(related='truck_id.challan_no')
    qty_total = fields.Float(related='truck_id.actual_qty_total', string='Received')
    partner_id = fields.Many2one('res.partner', string='Transport Agency',
                                 domain=lambda self: self.env['sg.import.truck']._transport_partner_domain())
    currency_id = fields.Many2one(related='wizard_id.currency_id')
    charge = fields.Monetary(string='Transport Charge')

    def _bill_description(self, order):
        self.ensure_one()
        truck = self.truck_id
        parts = [self.env._("Transport by truck %s", truck.name)]
        if truck.challan_no:
            parts.append(self.env._("challan %s", truck.challan_no))
        parts += [order.name, truck.sudo().picking_id.name]
        return ', '.join(part for part in parts if part)
