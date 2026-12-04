from odoo import fields, models


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    bd_vehicle = fields.Char(string="Vehicle Type & No", copy=False,
                             help="The vehicle carrying the goods (e.g. Covered Van, Dhaka Metro-U 11-2233): "
                                  "printed on the Mushok 6.3 of the invoice.")
