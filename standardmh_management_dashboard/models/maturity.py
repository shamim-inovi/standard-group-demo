from datetime import timedelta

from odoo import api, fields, models
from odoo.fields import Domain

SG_MATURITY_DAYS = 30


class SgMaturityMixin(models.AbstractModel):
    """A searchable "matures in the next 30 days" flag on a stored maturity_date, for the
    dashboard's lists and pivots: a spreadsheet domain is fixed, the flag follows today"""
    _name = 'sg.maturity.mixin'
    _description = "Maturity in the next 30 days"

    sg_matures_soon = fields.Boolean(
        string="Matures in 30 Days", compute='_compute_sg_matures_soon', search='_search_sg_matures_soon',
        help="The maturity date is today or in the next 30 days")

    def _sg_soon_range(self):
        today = fields.Date.context_today(self)
        return today, today + timedelta(days=SG_MATURITY_DAYS)

    @api.depends('maturity_date')
    def _compute_sg_matures_soon(self):
        start, end = self._sg_soon_range()
        for record in self:
            record.sg_matures_soon = bool(record.maturity_date) and start <= record.maturity_date <= end

    def _search_sg_matures_soon(self, operator, value):
        if operator != 'in':
            return NotImplemented
        start, end = self._sg_soon_range()
        soon = Domain('maturity_date', '>=', start) & Domain('maturity_date', '<=', end)
        if True in value and False in value:
            return Domain.TRUE
        return soon if True in value else ~soon


class SaleExportLc(models.Model):
    _name = 'sale.export.lc'
    _inherit = ['sale.export.lc', 'sg.maturity.mixin']


class PurchaseImportLc(models.Model):
    _name = 'purchase.import.lc'
    _inherit = ['purchase.import.lc', 'sg.maturity.mixin']
