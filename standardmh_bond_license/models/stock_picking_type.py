from odoo import fields, models


class StockPickingType(models.Model):
    _inherit = 'stock.picking.type'

    bond_deduct = fields.Boolean(
        string='Deduct Bond License',
        help="The purchased goods are deducted from the bond license when a transfer of this type is "
             "done, instead of at the receipt from the vendor: the company chooses the step (the "
             "storage into stock, an import route's customs release...). Goods that come through such "
             "a step are not deducted at an earlier one, and a step after an earlier deduction does "
             "not deduct again.")
