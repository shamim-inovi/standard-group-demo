from odoo import models


def _qty(value):
    """500.0 -> '500', 1234.5 -> '1,234.5'"""
    return '{:,.3f}'.format(value).rstrip('0').rstrip('.')


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def do_print_picking(self):
        """A receipt's Print button gives its Goods Receipt Note (the Picking Operations stay in
        the Print menu)"""
        if self and all(picking.picking_type_code == 'incoming' for picking in self):
            self.write({'printed': True})
            return self.env.ref('standard_group_demo.action_report_grn').report_action(self)
        return super().do_print_picking()

    def _grn_lines(self):
        """The GRN's lines: per move, the ordered quantity (PO), the received one and its lots"""
        self.ensure_one()
        lines = []
        for move in self.move_ids.filtered(lambda m: m.state != 'cancel'):
            po_line = move.purchase_line_id
            lines.append({
                'move': move,
                'product': move.product_id,
                'description': move.description_picking if move.description_picking and
                move.description_picking != move.product_id.name else '',
                'hs_code': move.product_id.hs_code or '',
                'ordered': '%s %s' % (_qty(po_line.product_qty), po_line.uom_id.name) if po_line else '',
                'received': '%s %s' % (_qty(move.quantity), move.uom_id.name),
                'lots': [(l.lot_id.name, '%s %s' % (_qty(l.quantity), move.uom_id.name))
                         for l in move.move_line_ids.filtered('lot_id')],
            })
        return lines

    def _grn_bond_licenses(self):
        """The bond licenses this receipt was deducted from"""
        self.ensure_one()
        return self.env['bond.license.deduction'].sudo().search([('picking_id', '=', self.id)]).license_id
