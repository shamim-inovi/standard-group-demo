from odoo import fields, models


class StockPickingType(models.Model):
    _inherit = 'stock.picking.type'

    bond_deduct = fields.Boolean(
        string='Deduct Bond License',
        help="The purchased goods are deducted from the bond license when a transfer of this type is "
             "done (an import route's customs release), instead of at the receipt from the vendor. "
             "Goods that come through such a step are not deducted when they reach the stock.")
