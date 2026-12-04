from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    # the costs a quotation's Incoterm leaves to the buyer, to compare quotations like for like
    vb_insurance_percent = fields.Float(
        string="Estimated Marine Insurance (%)", default=0.5,
        help="Added to a quotation in CFR, CPT, FOB, FCA or EXW (the seller does not insure): its normalised landed cost")
    vb_freight_percent = fields.Float(
        string="Estimated Freight (%)", default=5.0,
        help="Added to a quotation in FOB, FCA or EXW (the seller does not ship): its normalised landed cost")
