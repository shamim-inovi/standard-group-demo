from odoo import models
from odoo.exceptions import UserError


class StockLandedCost(models.Model):
    _inherit = 'stock.landed.cost'

    def button_validate(self):
        """A landed cost from a vendor bill (C&F, freight...): validated once the bill is posted"""
        for cost in self:
            if cost.vendor_bill_id and cost.vendor_bill_id.state != 'posted':
                raise UserError(self.env._(
                    "%(cost)s comes from the vendor bill %(bill)s, still %(state)s: post the bill first.",
                    cost=cost.name, bill=cost.vendor_bill_id.display_name,
                    state=dict(cost.vendor_bill_id._fields['state']._description_selection(self.env)).get(
                        cost.vendor_bill_id.state)))
        return super().button_validate()
