from odoo import api, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    """The export LC of the order: one LC per order, shared by the orders of a Master PI. Opened
    with the PI (or the confirmation) of a deemed export order, before the LC arrives."""
    _inherit = 'sale.order'

    export_lc_id = fields.Many2one('sale.export.lc', string="Export LC", copy=False, readonly=True,
                                   index='btree_not_null', ondelete='set null',
                                   help="The back-to-back LC of the order: its details, documents and status")
    export_lc_received = fields.Boolean(related='export_lc_id.lc_received', string="LC Received")

    _EXPORT_LC_TRIGGERS = {'sale_type', 'partner_id', 'state', 'pi_number', 'master_pi_id'}

    def _needs_export_lc(self):
        """A deemed export with its PI issued, or confirmed: it waits for an LC"""
        self.ensure_one()
        return self.sale_type == 'deemed_export' and self.state != 'cancel' and bool(
            self.pi_number or self.master_pi_id or self.state == 'sale')

    def _sync_export_lc(self):
        """Open the LC record of the orders that need one, one for the orders of a Master PI;
        delete the empty ones not needed"""
        for order in self.sudo().filtered(lambda o: o.state != 'cancel'):
            together = order | order.master_pi_id.order_ids.filtered(lambda o: o.state != 'cancel')
            lcs = together.export_lc_id
            if (lcs or order._needs_export_lc()) and (len(lcs) != 1 or any(not o.export_lc_id for o in together)):
                self.env['sale.export.lc']._open_for(order)
        self.sudo().export_lc_id._drop_when_empty()

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders.filtered(lambda o: o._needs_export_lc())._sync_export_lc()
        return orders

    def write(self, vals):
        moved = 'export_lc_id' in vals and not self.env.context.get('export_lc_joining') and self.sudo().filtered(
            lambda o: o.export_lc_id.id != vals['export_lc_id'])
        if moved:
            for lc in moved.export_lc_id.filtered(lambda l: l._is_locked()):
                raise UserError(self.env._(
                    "The documents of %s are with the buyer: no order can join or leave it.", lc.display_name))
        res = super().write(vals)
        if self._EXPORT_LC_TRIGGERS & set(vals):
            self._sync_export_lc()
        return res

    def unlink(self):
        lcs = self.sudo().export_lc_id
        res = super().unlink()
        lcs._drop_when_empty()
        return res

    def action_leave_export_lc(self):
        """Take the order out of an LC shared with others: it waits for its own"""
        for order in self:
            lc = order.export_lc_id
            if order.master_pi_id and len(order.master_pi_id.order_ids) > 1:
                raise UserError(self.env._(
                    "%(order)s is in the Master PI %(pi)s: its orders share one LC.",
                    order=order.name, pi=order.master_pi_id.pi_number))
            if len(lc.sudo().order_ids) < 2:
                raise UserError(self.env._("%s is the only order of its LC.", order.name))
            order.export_lc_id = False
            lc._message_log(body=self.env._("%s taken out of this LC.", order.name))
            order._sync_export_lc()
        return True

    def action_view_export_lc(self):
        """The LC of the order (its smart button)"""
        self.ensure_one()
        return self.export_lc_id._form_action()


class SaleMasterPi(models.Model):
    _inherit = 'sale.master.pi'

    export_lc_id = fields.Many2one('sale.export.lc', string="Export LC", compute='_compute_export_lc_id', store=True,
                                   index='btree_not_null')
    export_lc_received = fields.Boolean(related='export_lc_id.lc_received', string="LC Received")

    @api.depends('order_ids.export_lc_id')
    def _compute_export_lc_id(self):
        for pi in self:
            pi.export_lc_id = pi.order_ids.export_lc_id[:1]

    def action_view_export_lc(self):
        self.ensure_one()
        return self.export_lc_id._form_action()
