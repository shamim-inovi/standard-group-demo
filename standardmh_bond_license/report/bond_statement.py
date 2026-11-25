from odoo import api, fields, models


class ReportBondStatement(models.AbstractModel):
    _name = 'report.standardmh_bond_license.report_bond_statement'
    _description = 'Bond License Balance Statement'

    @api.model
    def _get_report_values(self, docids, data=None):
        data = data or {}
        licenses = self.env['bond.license'].browse(docids)
        date_from = fields.Date.to_date(data.get('date_from')) if data.get('date_from') else None
        date_to = fields.Date.to_date(data.get('date_to')) if data.get('date_to') else None
        statements = {}
        for license in licenses:
            start = date_from or license.date_start
            end = date_to or min(license.date_end, fields.Date.context_today(self))
            items = []
            for line in license.line_ids:
                before = sum(line.deduction_ids.filtered(lambda d: d.date < start).mapped('qty'))
                period = line.deduction_ids.filtered(lambda d: start <= d.date <= end).sorted(lambda d: (d.date, d.id))
                used_to_end = before + sum(period.mapped('qty'))
                items.append({
                    'line': line,
                    'before': before,
                    'deductions': period,
                    'period_qty': sum(period.mapped('qty')),
                    'used': used_to_end,
                    'remaining': line.permitted_qty - used_to_end,
                })
            statements[license.id] = {'date_from': start, 'date_to': end, 'items': items}
        return {
            'doc_ids': docids,
            'doc_model': 'bond.license',
            'docs': licenses,
            'statements': statements,
        }
