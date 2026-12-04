from odoo import fields, models


class SuppliesAcceptJustificationWizard(models.TransientModel):
    """Accepting a quotation that is not the lowest offer (L1): why, kept on the requisition"""
    _name = 'supplies.accept.justification.wizard'
    _description = 'Why accept a quotation other than the lowest'

    order_id = fields.Many2one('purchase.order', required=True)
    lowest_text = fields.Char(compute='_compute_lowest_text')
    reason = fields.Text(required=True)

    def _compute_lowest_text(self):
        for wizard in self:
            peers = wizard.order_id.rfp_id.rfq_ids.filtered(lambda q: q.state != 'cancel')
            lowest = peers.filtered('is_l1')[:1]
            wizard.lowest_text = lowest and self.env._(
                "The lowest offer (L1) is %(order)s from %(vendor)s.", order=lowest.name, vendor=lowest.partner_id.name)

    def action_accept(self):
        self.ensure_one()
        return self.order_id.with_context(accept_justification=self.reason).action_accept_quotation()
