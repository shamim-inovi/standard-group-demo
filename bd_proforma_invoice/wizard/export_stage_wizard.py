from markupsafe import Markup

from odoo import fields, models
from odoo.tools import format_date


class SaleExportStageWizard(models.TransientModel):
    """The buyer's answer to the documents sent: accepted (with its date), or an amendment asked"""
    _name = 'sale.export.stage.wizard'
    _description = "Buyer's Answer to the Export Documents"

    order_id = fields.Many2one('sale.order', required=True, ondelete='cascade')
    mode = fields.Selection([('accepted', "Accepted"), ('amendment', "Amendment Requested")], required=True)
    acceptance_date = fields.Date(default=fields.Date.context_today)
    reason = fields.Text(string="What to Amend")

    def action_apply(self):
        self.ensure_one()
        order = self.order_id
        if self.mode == 'accepted':
            order.write({'export_stage': 'accepted', 'acceptance_date': self.acceptance_date,
                         'amendment_reason': False})
            body = self.env._("The buyer accepted the documents on %s.", format_date(self.env, self.acceptance_date))
            if order.maturity_date:
                body += ' ' + self.env._("Maturity date: %s.", format_date(self.env, order.maturity_date))
        else:
            order.write({'export_stage': 'amendment', 'amendment_reason': self.reason})
            body = Markup('%s<br/>%s') % (self.env._("The buyer asks for an amendment:"), self.reason or '')
        order.message_post(body=body)
        return {'type': 'ir.actions.act_window_close'}
