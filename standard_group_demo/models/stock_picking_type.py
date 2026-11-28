from odoo import fields, models


class StockPickingType(models.Model):
    _inherit = 'stock.picking.type'

    sg_document_names = fields.Text(
        string='Documents to Upload',
        help="One document per line. Every transfer of this type gets an Upload Document activity "
             "for each (the import route: bill of lading, bill of entry...); uploading the file from "
             "the activity marks it done.")

    def _sg_document_list(self):
        self.ensure_one()
        return [name.strip() for name in (self.sg_document_names or '').splitlines() if name.strip()]
