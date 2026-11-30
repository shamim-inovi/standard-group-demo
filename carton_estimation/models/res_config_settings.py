from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    carton_tmpl_id = fields.Many2one(related='company_id.carton_tmpl_id', readonly=False)
    carton_ply_attribute_id = fields.Many2one(related='company_id.carton_ply_attribute_id', readonly=False)
    carton_size_attribute_id = fields.Many2one(related='company_id.carton_size_attribute_id', readonly=False)
    carton_grade_attribute_id = fields.Many2one(related='company_id.carton_grade_attribute_id', readonly=False)
    carton_reel_tmpl_id = fields.Many2one(related='company_id.carton_reel_tmpl_id', readonly=False)
    carton_liner_value_id = fields.Many2one(related='company_id.carton_liner_value_id', readonly=False)
    carton_fluting_value_id = fields.Many2one(related='company_id.carton_fluting_value_id', readonly=False)
    carton_gsm_attribute_id = fields.Many2one(related='company_id.carton_gsm_attribute_id', readonly=False)
    carton_deckle_attribute_id = fields.Many2one(related='company_id.carton_deckle_attribute_id', readonly=False)
    carton_starch_product_id = fields.Many2one(related='company_id.carton_starch_product_id', readonly=False)
    carton_ink_product_id = fields.Many2one(related='company_id.carton_ink_product_id', readonly=False)
    carton_wire_product_id = fields.Many2one(related='company_id.carton_wire_product_id', readonly=False)
    carton_scrap_product_id = fields.Many2one(related='company_id.carton_scrap_product_id', readonly=False)
    carton_pricelist_id = fields.Many2one(related='company_id.carton_pricelist_id', readonly=False)
    carton_code_prefix = fields.Char(related='company_id.carton_code_prefix', readonly=False)
    carton_margin = fields.Float(related='company_id.carton_margin', readonly=False)
    carton_lead_stage_id = fields.Many2one(related='company_id.carton_lead_stage_id', readonly=False)
