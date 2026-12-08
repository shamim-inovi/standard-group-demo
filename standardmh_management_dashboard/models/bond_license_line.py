from odoo import api, fields, models
from odoo.fields import Domain


class BondLicenseLine(models.Model):
    _inherit = 'bond.license.line'

    sg_low_balance = fields.Boolean(
        string="Low Balance", compute='_compute_sg_low_balance', search='_search_sg_low_balance',
        help="The remaining quantity is under the item's Low Balance (%)")

    @api.depends('remaining_pct', 'low_balance_pct')
    def _compute_sg_low_balance(self):
        for line in self:
            line.sg_low_balance = line.remaining_pct < line.low_balance_pct

    def _search_sg_low_balance(self, operator, value):
        """Two columns compared: in SQL, not expressible as a domain leaf"""
        if operator != 'in':
            return NotImplemented
        if True in value and False in value:
            return Domain.TRUE
        self.env['bond.license.line'].flush_model(['remaining_pct', 'low_balance_pct'])
        self.env.cr.execute("SELECT id FROM bond_license_line WHERE remaining_pct < low_balance_pct")
        low = Domain('id', 'in', [row[0] for row in self.env.cr.fetchall()])
        return low if True in value else ~low
