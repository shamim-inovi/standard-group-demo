from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    po_approval_enabled = fields.Boolean(
        string="PO Approval",
        help="Purchase orders are confirmed (and sent to the supplier) only once every PO Approval Step approved")
    lc_maturity_reminder_days = fields.Integer(
        string="LC Maturity Reminder (days)", default=7,
        help="An accepted import LC reminds the Procurement Managers this many days before its maturity")
    lc_margin_percent = fields.Float(
        string="LC Margin (%)", default=10.0, digits=(5, 2),
        help="The default margin of a new import LC: the part of its value the bank takes when it opens it")
