from odoo import fields, models


class LcRequiredDocument(models.Model):
    """A document the LC asks the beneficiary to present (Delivery Challan, Commercial Invoice...)"""
    _name = 'lc.required.document'
    _description = "LC Required Document"
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
