from collections import defaultdict

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command


def _qty(value):
    """500.0 -> '500', 1234.5 -> '1,234.5'"""
    return '{:,.3f}'.format(value).rstrip('0').rstrip('.')


class SgImportTruck(models.Model):
    """A truck of the C&F agent's truck manifest: loaded at Customs Release & Dispatch, checked at
    the factory's Gate Entry against what it brought"""
    _name = 'sg.import.truck'
    _description = 'Import Truck (Truck Manifest)'
    _order = 'dispatch_date, id'

    name = fields.Char(string='Truck No.', required=True)
    picking_id = fields.Many2one(
        'stock.picking', string='Dispatch', required=True, ondelete='cascade', index=True,
        help="The Customs Release & Dispatch transfer the truck was loaded on")
    gate_picking_id = fields.Many2one(
        'stock.picking', string='Gate Entry', index=True, readonly=True, copy=False,
        help="The Gate Entry transfer the truck is checked on (set when the dispatch is done)")
    company_id = fields.Many2one(related='picking_id.company_id', store=True)
    purchase_id = fields.Many2one('purchase.order', string='Purchase Order', compute='_compute_purchase_id')
    cf_agent_id = fields.Many2one('res.partner', string='C&F Agent', compute='_compute_purchase_id')
    driver_name = fields.Char(string='Driver')
    driver_mobile = fields.Char(string='Driver Mobile')
    challan_no = fields.Char(string='C&F Challan No.')
    dispatch_date = fields.Datetime(string='Dispatched', default=fields.Datetime.now)
    line_ids = fields.One2many('sg.import.truck.line', 'truck_id', string='Goods', copy=True)
    attachment_ids = fields.Many2many(
        'ir.attachment', 'sg_import_truck_report_rel', 'truck_id', 'attachment_id', string='Truck Report',
        help="The C&F agent's truck report (truck challan) for this truck")
    state = fields.Selection([
        ('dispatched', 'Dispatched'),
        ('arrived', 'Arrived'),
        ('checked_ok', 'Checked OK'),
        ('mismatch', 'Mismatch'),
    ], default='dispatched', required=True, copy=False, index=True)
    # at the gate
    arrival_date = fields.Datetime(string='Arrived', copy=False)
    not_arrived = fields.Boolean(string='Did Not Arrive', copy=False,
                                 help="The truck of the manifest never reached the gate: checked as a mismatch")
    damaged = fields.Boolean(string='Damage Noted', copy=False)
    condition_note = fields.Text(string='Condition', copy=False)
    photo_ids = fields.Many2many(
        'ir.attachment', 'sg_import_truck_photo_rel', 'truck_id', 'attachment_id', string='Photos', copy=False)
    mismatch_report_id = fields.Many2one('ir.attachment', string='Mismatch Report', readonly=True, copy=False)
    qty_total = fields.Float(string='Quantity', compute='_compute_totals', digits='Product Unit')
    reels_total = fields.Integer(string='Reels / Packages', compute='_compute_totals')
    actual_qty_total = fields.Float(string='Received', compute='_compute_totals', digits='Product Unit')
    actual_reels_total = fields.Integer(string='Reels Received', compute='_compute_totals')

    @api.depends('picking_id')
    def _compute_purchase_id(self):
        for truck in self:
            truck.purchase_id = truck.picking_id._sg_import_order()
            truck.cf_agent_id = truck.purchase_id.sg_cf_agent_id

    @api.depends('line_ids.qty', 'line_ids.reels', 'line_ids.actual_qty', 'line_ids.actual_reels')
    def _compute_totals(self):
        for truck in self:
            truck.qty_total = sum(truck.line_ids.mapped('qty'))
            truck.reels_total = sum(truck.line_ids.mapped('reels'))
            truck.actual_qty_total = sum(truck.line_ids.mapped('actual_qty'))
            truck.actual_reels_total = sum(truck.line_ids.mapped('actual_reels'))

    @api.model_create_multi
    def create(self, vals_list):
        trucks = super().create(vals_list)
        trucks.picking_id.filtered(lambda p: p.state == 'done')._sg_link_trucks_to_gate()
        return trucks

    def _check_gate_open(self):
        for truck in self:
            if truck.gate_picking_id.state in ('done', 'cancel'):
                raise UserError(self.env._("%(truck)s: the gate entry %(gate)s is closed already.",
                                           truck=truck.name, gate=truck.gate_picking_id.name))

    def action_arrived(self):
        self._check_gate_open()
        for truck in self.filtered(lambda t: t.state == 'dispatched'):
            truck.write({'state': 'arrived', 'arrival_date': truck.arrival_date or fields.Datetime.now(),
                         'not_arrived': False})

    def action_reset(self):
        """Back to arrived, to correct what the gate recorded (the report already sent stays)"""
        self._check_gate_open()
        self.filtered(lambda t: t.state in ('checked_ok', 'mismatch')).state = 'arrived'

    def _sg_differences(self):
        """What differs between the manifest and the gate: a list of texts (empty: all right)"""
        self.ensure_one()
        differences = []
        if self.not_arrived:
            return [self.env._("The truck did not arrive.")]
        for line in self.line_ids:
            if line.product_id.uom_id.compare(line.actual_qty, line.qty):
                differences.append(self.env._(
                    "%(product)s%(lot)s: %(actual)s %(uom)s received, %(qty)s %(uom)s on the manifest",
                    product=line.product_id.display_name, lot=' (%s)' % line.lot_id.name if line.lot_id else '',
                    actual=_qty(line.actual_qty), qty=_qty(line.qty), uom=line.product_id.uom_id.name))
            if line.actual_reels != line.reels:
                differences.append(self.env._(
                    "%(product)s%(lot)s: %(actual)s reels / packages received, %(reels)s on the manifest",
                    product=line.product_id.display_name, lot=' (%s)' % line.lot_id.name if line.lot_id else '',
                    actual=line.actual_reels, reels=line.reels))
        if self.damaged:
            differences.append(self.env._("Damage noted: %s", self.condition_note or self.env._("see the photos")))
        return differences

    def action_check(self):
        """The gate's check: as on the manifest (checked OK), or a mismatch, reported (PDF on the gate
        entry and in the PO's documents, email to the C&F agent and the procurement team)"""
        self._check_gate_open()
        for truck in self:
            if truck.state not in ('dispatched', 'arrived'):
                continue
            if not truck.gate_picking_id:
                raise UserError(self.env._("%s: the dispatch is not done yet, the truck is not at a gate entry.",
                                           truck.name))
            vals = {'arrival_date': truck.arrival_date or (False if truck.not_arrived else fields.Datetime.now())}
            if truck.not_arrived:
                truck.line_ids.write({'actual_qty': 0, 'actual_reels': 0})
            differences = truck._sg_differences()
            vals['state'] = 'mismatch' if differences else 'checked_ok'
            truck.write(vals)
            if differences:
                truck._sg_report_mismatch(differences)
            else:
                truck.gate_picking_id.message_post(body=self.env._(
                    "Truck %(truck)s checked: as on the manifest (%(qty)s).",
                    truck=truck.name, qty=_qty(truck.actual_qty_total)))

    def _sg_mismatch_partners(self):
        """Who is told of a mismatch: the C&F agent, the PO's buyer and the procurement managers"""
        self.ensure_one()
        users = self.purchase_id.user_id
        managers = self.env.ref('VendorBid.group_supplies_approver', raise_if_not_found=False)
        if managers:
            users |= managers.sudo().all_user_ids
        users = users.filtered(lambda u: u.active and not u.share and u.id != SUPERUSER_ID
                               and self.company_id in u.company_ids)
        partners = self.cf_agent_id | users.partner_id
        return partners

    def _sg_report_mismatch(self, differences):
        self.ensure_one()
        gate = self.gate_picking_id
        pdf = self.env['ir.actions.report'].sudo()._render_qweb_pdf(
            'standard_group_demo.action_report_gate_mismatch', self.ids)[0]
        attachment = self.env['ir.attachment'].sudo().create({
            'name': self.env._("Gate Mismatch - %(gate)s - %(truck)s.pdf", gate=gate.name, truck=self.name),
            'type': 'binary',
            'raw': pdf,
            'res_model': 'stock.picking',
            'res_id': gate.id,
            'mimetype': 'application/pdf',
        })
        self.mismatch_report_id = attachment
        gate.message_post(
            body=self.env._("Truck %(truck)s: mismatch with the manifest. %(differences)s",
                            truck=self.name, differences=' '.join(differences)),
            attachment_ids=attachment.ids)
        partners = self._sg_mismatch_partners()
        template = self.env.ref('standard_group_demo.mail_template_gate_mismatch', raise_if_not_found=False)
        if template and partners:
            template.sudo().send_mail(self.id, email_values={
                'recipient_ids': [Command.set(partners.ids)],
                'attachment_ids': [Command.set(attachment.ids)],
            })


class SgImportTruckLine(models.Model):
    """Goods on a truck: on the manifest (C&F) and as received at the gate"""
    _name = 'sg.import.truck.line'
    _description = 'Import Truck Goods'
    _order = 'truck_id, id'

    truck_id = fields.Many2one('sg.import.truck', required=True, ondelete='cascade', index=True)
    picking_id = fields.Many2one(related='truck_id.picking_id', store=True)
    product_id = fields.Many2one('product.product', required=True)
    product_ids_allowed = fields.Many2many('product.product', compute='_compute_product_ids_allowed')
    lot_id = fields.Many2one('stock.lot', string='Lot / Reel', domain="[('product_id', '=', product_id)]")
    uom_id = fields.Many2one(related='product_id.uom_id', string='Unit')
    qty = fields.Float(string='Quantity', digits='Product Unit', required=True)
    reels = fields.Integer(string='Reels / Packages')
    actual_qty = fields.Float(string='Received', digits='Product Unit', compute='_compute_actual',
                              store=True, readonly=False)
    actual_reels = fields.Integer(string='Reels Received', compute='_compute_actual', store=True, readonly=False)
    difference_qty = fields.Float(string='Difference', digits='Product Unit', compute='_compute_difference',
                                  store=True)
    difference_reels = fields.Integer(string='Reels Difference', compute='_compute_difference', store=True)

    @api.depends('truck_id.picking_id')
    def _compute_product_ids_allowed(self):
        for line in self:
            line.product_ids_allowed = line.truck_id.picking_id.move_ids.product_id

    @api.depends('qty', 'reels')
    def _compute_actual(self):
        """As on the manifest until the gate says otherwise"""
        for line in self:
            line.actual_qty = line.qty
            line.actual_reels = line.reels

    @api.depends('qty', 'reels', 'actual_qty', 'actual_reels')
    def _compute_difference(self):
        for line in self:
            line.difference_qty = line.actual_qty - line.qty
            line.difference_reels = line.actual_reels - line.reels

    @api.constrains('qty', 'product_id', 'truck_id')
    def _check_manifest_qty(self):
        """The trucks carry no more than the transfer"""
        for picking in self.truck_id.picking_id:
            loaded = defaultdict(float)
            for line in picking.sg_truck_ids.line_ids:
                loaded[line.product_id] += line.qty
            for product, qty in loaded.items():
                demand = picking._sg_demand(product)
                if product.uom_id.compare(qty, demand) > 0:
                    raise ValidationError(self.env._(
                        "%(product)s: %(qty)s %(uom)s on the trucks, more than the %(demand)s %(uom)s of %(picking)s.",
                        product=product.display_name, qty=_qty(qty), demand=_qty(demand),
                        uom=product.uom_id.name, picking=picking.name))


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    sg_cf_agent_id = fields.Many2one('res.partner', string='C&F Agent', compute='_compute_sg_import')
    sg_is_release = fields.Boolean(compute='_compute_sg_import')
    sg_is_gate = fields.Boolean(compute='_compute_sg_import')
    sg_truck_ids = fields.One2many('sg.import.truck', 'picking_id', string='Trucks')
    sg_gate_truck_ids = fields.One2many('sg.import.truck', 'gate_picking_id', string='Trucks at the Gate')
    sg_truck_warning = fields.Char(compute='_compute_sg_truck_warning')
    sg_truck_status = fields.Char(string='Trucks', compute='_compute_sg_truck_status')
    sg_truck_mismatch = fields.Boolean(string='Truck Mismatch', compute='_compute_sg_truck_mismatch', store=True)

    def _sg_import_order(self):
        """The purchase order the transfer's goods were bought with"""
        self.ensure_one()
        order = self._order_documents_order() if self.id else False
        return order if order and order._name == 'purchase.order' else self.env['purchase.order']

    @api.depends('picking_type_id')
    def _compute_sg_import(self):
        release = self.env.ref('standard_group_demo.pkg_picking_type_import_release', raise_if_not_found=False)
        gate = self.env.ref('standard_group_demo.pkg_picking_type_import_gate', raise_if_not_found=False)
        discharge = self.env.ref('standard_group_demo.pkg_picking_type_import_discharge', raise_if_not_found=False)
        for picking in self:
            is_discharge = bool(discharge) and picking.picking_type_id == discharge
            picking.sg_is_release = bool(release) and picking.picking_type_id == release
            picking.sg_is_gate = bool(gate) and picking.picking_type_id == gate
            picking.sg_cf_agent_id = picking._sg_import_order().sg_cf_agent_id \
                if is_discharge or picking.sg_is_release or picking.sg_is_gate or picking.picking_type_id.code == 'incoming' else False

    def _sg_demand(self, product):
        self.ensure_one()
        return sum(move.uom_id._compute_quantity(move.product_uom_qty, product.uom_id)
                   for move in self.move_ids if move.product_id == product and move.state != 'cancel')

    @api.depends('sg_truck_ids.line_ids.qty', 'move_ids.product_uom_qty')
    def _compute_sg_truck_warning(self):
        for picking in self:
            warning = False
            if picking.sg_truck_ids:
                loaded = defaultdict(float)
                for line in picking.sg_truck_ids.line_ids:
                    loaded[line.product_id] += line.qty
                missing = []
                for product in picking.move_ids.product_id:
                    rest = picking._sg_demand(product) - loaded[product]
                    if not product.uom_id.is_zero(rest) and rest > 0:
                        missing.append('%s %s %s' % (_qty(rest), product.uom_id.name, product.display_name))
                if missing:
                    warning = self.env._("Not on a truck yet (more trucks may follow): %s", ', '.join(missing))
            picking.sg_truck_warning = warning

    @api.depends('sg_truck_ids.state', 'sg_gate_truck_ids.state')
    def _compute_sg_truck_status(self):
        for picking in self:
            trucks = picking.sg_gate_truck_ids or picking.sg_truck_ids
            if not trucks:
                picking.sg_truck_status = False
                continue
            arrived = trucks.filtered(lambda t: t.state != 'dispatched' and not t.not_arrived)
            mismatch = trucks.filtered(lambda t: t.state == 'mismatch')
            status = self.env._("%(count)s trucks, %(arrived)s arrived", count=len(trucks), arrived=len(arrived))
            if mismatch:
                status += self.env._(", %s mismatch", len(mismatch))
            picking.sg_truck_status = status

    @api.depends('sg_gate_truck_ids.state')
    def _compute_sg_truck_mismatch(self):
        for picking in self:
            picking.sg_truck_mismatch = any(t.state == 'mismatch' for t in picking.sg_gate_truck_ids)

    def _sg_link_trucks_to_gate(self):
        """A dispatch done: its trucks expected at the gate entry its goods go to next"""
        for picking in self.filtered(lambda p: p.state == 'done' and p.sg_truck_ids):
            gate = picking.move_ids.move_dest_ids.picking_id.filtered(
                lambda p: p.sg_is_gate and p.state not in ('done', 'cancel'))[:1]
            if gate:
                picking.sg_truck_ids.filtered(lambda t: not t.gate_picking_id).gate_picking_id = gate

    @api.depends('state', 'claim_ids.state', 'claim_ids.line_ids.lot_id', 'move_ids.quantity',
                 'sg_gate_truck_ids.state', 'sg_gate_truck_ids.line_ids.actual_qty')
    def _compute_claim_offers(self):
        """Offered again when a truck is checked at the gate"""
        return super()._compute_claim_offers()

    def _claim_shortage_lines(self):
        """A gate entry with trucks: the shortage is the trucks' (manifest against received, per
        product), as soon as a truck is checked as a mismatch (standardmh_purchase_claim)"""
        self.ensure_one()
        trucks = self.sg_gate_truck_ids
        if not self.sg_is_gate or not trucks.filtered(lambda t: t.state == 'mismatch'):
            return super()._claim_shortage_lines()
        expected, received = defaultdict(float), defaultdict(float)
        for line in trucks.line_ids:
            expected[line.product_id] += line.qty
            received[line.product_id] += line.actual_qty
        return [{'product': product, 'qty_expected': qty, 'qty_received': received[product],
                 'reason': self.env._("Gate mismatch: %s", ', '.join(
                     trucks.filtered(lambda t: t.state == 'mismatch').mapped('name')))}
                for product, qty in expected.items() if product.uom_id.compare(received[product], qty) < 0]

    def _sg_check_port_discharge(self):
        """Port Discharge: the C&F agent clears the goods from here on, with the LC's documents:
        the purchase order needs its C&F Agent and, bought against an LC, the import LC's
        Documents Received step done"""
        discharge = self.env.ref('standard_group_demo.pkg_picking_type_import_discharge', raise_if_not_found=False)
        for picking in self.filtered(lambda p: discharge and p.picking_type_id == discharge):
            # sudo: the stock user may not read purchase orders
            orders = picking.sudo()._grn_moves().purchase_line_id.order_id or picking.sudo()._sg_import_order()
            missing = orders.filtered(lambda o: not o.sg_cf_agent_id)
            if missing:
                raise UserError(self.env._(
                    "%(picking)s cannot be validated: no C&F Agent on %(orders)s. Set it on the purchase order, "
                    "LC & Import tab, C&F Agent.",
                    picking=picking.name, orders=', '.join(missing.mapped('name'))))
            for order in orders:
                lc = order.import_lc_ids.filtered(lambda l: l.state != 'cancelled')[:1]
                if not lc and order.lc_type:
                    raise UserError(self.env._(
                        "%(picking)s cannot be validated: %(order)s is bought against an LC and has no import LC "
                        "yet. Create it and mark its Documents Received.", picking=picking.name, order=order.name))
                if lc and lc.state not in ('docs_received', 'accepted', 'paid'):
                    raise UserError(self.env._(
                        "%(picking)s cannot be validated: the documents of the import LC %(lc)s (%(order)s) are not "
                        "received yet. Press Documents Received on the import LC first.",
                        picking=picking.name, lc=lc.name, order=order.name))

    def _action_done(self):
        self._sg_check_port_discharge()  # every way to validate (backorder, several at once...)
        res = super()._action_done()
        self.filtered('sg_is_release')._sg_link_trucks_to_gate()
        return res

    def button_validate(self):
        self._sg_check_port_discharge()  # before any dialog
        for picking in self.filtered(lambda p: p.sg_is_gate and p.sg_gate_truck_ids):
            unchecked = picking.sg_gate_truck_ids.filtered(lambda t: t.state in ('dispatched', 'arrived'))
            if unchecked:
                raise UserError(self.env._(
                    "Check every truck before validating %(gate)s (Check Truck, or Did Not Arrive): %(trucks)s.",
                    gate=picking.name, trucks=', '.join(unchecked.mapped('name'))))
            picking._sg_apply_truck_quantities()
        return super().button_validate()

    def _sg_apply_truck_quantities(self):
        """The gate entry receives what the trucks brought (per lot when the manifest gives the
        reels): less than expected, Odoo then asks for a backorder"""
        self.ensure_one()
        lines = self.sg_gate_truck_ids.line_ids
        for move in self.move_ids.filtered(lambda m: m.state not in ('done', 'cancel')):
            product_lines = lines.filtered(lambda l: l.product_id == move.product_id)
            if not product_lines:
                continue
            actual = move.product_id.uom_id._compute_quantity(sum(product_lines.mapped('actual_qty')), move.uom_id)
            by_lot = defaultdict(float)
            for line in product_lines.filtered('lot_id'):
                by_lot[line.lot_id] += line.actual_qty
            if by_lot and move.has_tracking != 'none':
                for move_line in move.move_line_ids:
                    if move_line.lot_id in by_lot:
                        move_line.quantity = move.product_id.uom_id._compute_quantity(
                            by_lot.pop(move_line.lot_id), move_line.uom_id)
                    else:
                        move_line.unlink()
                move.picked = True
            else:
                move.quantity = actual
                move.picked = True


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    def _sg_cf_agent_domain(self):
        category = self.env.ref('standard_group_demo.pkg_partner_category_cf_agent', raise_if_not_found=False)
        return [('category_id', 'in', category.ids)] if category else []

    sg_cf_agent_id = fields.Many2one(
        'res.partner', string='C&F Agent', domain=_sg_cf_agent_domain, tracking=True,
        help="The clearing and forwarding agent of the import (partners tagged C&F Agent): gets the gate "
             "mismatch reports of its trucks. Required to validate the Port Discharge.")
