from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """The raw materials' reordering rules were Auto (20.0.2.16.0): Manual now. The data file is
    noupdate, so the rules already created are switched here, once."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    ids = env['ir.model.data'].search([
        ('module', '=', 'standard_group_demo'),
        ('model', '=', 'stock.warehouse.orderpoint'),
    ]).mapped('res_id')
    env['stock.warehouse.orderpoint'].browse(ids).exists().write({'trigger': 'manual'})
