from odoo import fields, models


class ResCompany(models.Model):
    """Which product and attributes the carton Estimation works with (Sales settings): nothing is
    looked up by name."""
    _inherit = 'res.company'

    carton_tmpl_id = fields.Many2one('product.template', string="Carton Product",
                                     help="The carton product: its variants are the cartons (ply x size x paper grade).")
    carton_ply_attribute_id = fields.Many2one('product.attribute', string="Ply Attribute")
    carton_size_attribute_id = fields.Many2one('product.attribute', string="Size Attribute",
                                               help="Values like 300x200x200 mm (L x W x H, inside).")
    carton_grade_attribute_id = fields.Many2one('product.attribute', string="Paper Grade Attribute",
                                                help="Values with the liner and fluting GSM, like L150/F100.")
    carton_reel_tmpl_id = fields.Many2one('product.template', string="Paper Reel Product",
                                          help="The kraft paper reel: its variants are paper type x GSM x reel width.")
    carton_liner_value_id = fields.Many2one('product.attribute.value', string="Liner Paper Value")
    carton_fluting_value_id = fields.Many2one('product.attribute.value', string="Fluting Paper Value")
    carton_gsm_attribute_id = fields.Many2one('product.attribute', string="GSM Attribute")
    carton_deckle_attribute_id = fields.Many2one('product.attribute', string="Reel Width Attribute",
                                                 help='Values like 54" (inches) or 1372 mm.')
    carton_starch_product_id = fields.Many2one('product.product', string="Starch")
    carton_ink_product_id = fields.Many2one('product.product', string="Ink")
    carton_wire_product_id = fields.Many2one('product.product', string="Stitching Wire")
    carton_scrap_product_id = fields.Many2one('product.product', string="Paper Scrap",
                                              help="The by-product (edge trim and slots), valued at its Sales Price per kg.")
    carton_pricelist_id = fields.Many2one('product.pricelist', string="Carton Pricelist",
                                          help="Where a new carton gets its price (fixed price of the variant).")
    carton_code_prefix = fields.Char(string="Carton Code Prefix", help="e.g. FG-CTN: FG-CTN-3P-600X500X400-L180F120")
    carton_lead_stage_id = fields.Many2one(
        'crm.stage', string="Lead Stage at Estimation",
        help="An estimation saved for a lead moves it to this stage (never back: a lead in a later "
             "stage or won stays). Empty: the lead stays where it is.")
    carton_margin = fields.Float(string="Default Markup on Cost (%)", default=50.0,
                                 help="The Estimation's default markup: price = cost x (1 + markup)")
