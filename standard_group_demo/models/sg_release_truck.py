from odoo import fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class StockPicking(models.Model):
    """The Customs Release & Dispatch waits for the number of the truck that takes the goods:
    Validate opens a dialog that asks for it, and puts it in the truck manifest"""
    _inherit = 'stock.picking'

    def _sg_truck_missing(self):
        self.ensure_one()
        return self.sg_is_release and self.state not in ('done', 'cancel') \
            and not any((truck.name or '').strip() for truck in self.sg_truck_ids)

    def _sg_check_truck(self):
        missing = self.filtered(lambda p: p._sg_truck_missing())
        if missing:
            raise UserError(self.env._("Enter the truck number before validating Customs Release & Dispatch (%s).",
                                       ', '.join(missing.mapped('name'))))

    def _action_done(self):
        self._sg_check_truck()  # every way to validate
        return super()._action_done()

    def button_validate(self):
        """One Customs Release & Dispatch: the dialog that asks for the truck; several: the message"""
        if len(self) == 1 and self._sg_truck_missing():
            return self._sg_open_truck_wizard()
        self._sg_check_truck()
        return super().button_validate()

    def _sg_open_truck_wizard(self):
        self.ensure_one()
        wizard = self.env['sg.release.truck.wizard'].create({'picking_id': self.id})
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Truck: %s", self.name),
            'res_model': wizard._name,
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }


class SgReleaseTruckWizard(models.TransientModel):
    _name = 'sg.release.truck.wizard'
    _description = 'Customs Release & Dispatch: Truck Number'

    picking_id = fields.Many2one('stock.picking', required=True, readonly=True, ondelete='cascade')
    truck_number = fields.Char()  # required in the view: the dialog opens without it
    driver_name = fields.Char()
    driver_phone = fields.Char()

    def _save(self):
        """The truck, in the transfer's truck manifest"""
        self.ensure_one()
        number = (self.truck_number or '').strip()
        if not number:
            raise UserError(self.env._("Enter the truck number."))
        self.picking_id.sg_truck_ids = [Command.create({
            'name': number, 'driver_name': self.driver_name, 'driver_mobile': self.driver_phone})]

    def action_save(self):
        self._save()
        return {'type': 'ir.actions.act_window_close'}

    def action_validate(self):
        self._save()
        return self.picking_id.button_validate()
