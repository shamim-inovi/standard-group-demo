import re

from odoo import api, fields, models


class ProductAttribute(models.Model):
    _inherit = 'product.attribute'

    display_single_value = fields.Boolean(
        string="Show a Single Value",
        help="Show this attribute in the variant's name and Attributes even when the product has "
             "only one value of it (Odoo hides them otherwise): the carton's ply and size.",
    )


class ProductTemplateAttributeValue(models.Model):
    _inherit = 'product.template.attribute.value'

    def _is_from_single_value_line(self, only_active=True):
        if self.attribute_id.display_single_value:
            return False
        return super()._is_from_single_value_line(only_active=only_active)


class ProductProduct(models.Model):
    _inherit = 'product.product'

    # the variant's Attributes: also the single values of the attributes always shown
    product_template_variant_value_ids = fields.Many2many(
        domain=['|', ('attribute_line_id.value_count', '>', 1),
                ('attribute_id.display_single_value', '=', True)],
    )


# Lot numbers per variant: the product's Lot Code and its attribute values' codes, then an integer
# sequence (Kraft Paper Reel, Liner, 150, 42" -> KPR-L-150-42-00001). The variant's sequence is the
# one Odoo uses everywhere (Generate Lots fills the first lot with it and moves it on, a new lot,
# a manufacturing order); a product without a Lot Code keeps its template's (Custom Lot/Serial).

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    lot_code = fields.Char(
        string='Lot Code',
        help="Short form of the product in its lot numbers, followed by the codes of the variant's "
             "attribute values and a sequence number: KPR-L-150-42-00001. Empty: the Custom "
             "Lot/Serial sequence.")


class ProductAttributeValue(models.Model):
    _inherit = 'product.attribute.value'

    lot_code = fields.Char(
        string='Lot Code',
        help="This value in the lot numbers of the products that have a Lot Code (Liner: L). Empty: "
             "the value's name, letters and digits only (42\" gives 42).")


class ProductProductLot(models.Model):
    _inherit = 'product.product'

    lot_sequence_id = fields.Many2one(
        'ir.sequence', string='Serial/Lot Numbers Sequence', compute='_compute_lot_sequence_id',
        store=True, readonly=False, index='btree_not_null',
        help="This variant's lot sequence: from the product's Lot Code and the attribute values, "
             "else the product's Custom Lot/Serial")

    @api.depends('product_tmpl_id.lot_code', 'product_tmpl_id.lot_sequence_id',
                 'product_template_attribute_value_ids.product_attribute_value_id.lot_code',
                 'product_template_attribute_value_ids.name')
    def _compute_lot_sequence_id(self):
        for product in self:
            prefix = product._sg_lot_prefix()
            product.lot_sequence_id = self.env['ir.sequence']._sg_lot_sequence(prefix) if prefix \
                else product.product_tmpl_id.lot_sequence_id

    def _sg_lot_prefix(self):
        """KPR-L-150-42- : the Lot Code, the attribute values in the attributes' order"""
        self.ensure_one()
        code = (self.product_tmpl_id.lot_code or '').strip()
        if not code:
            return False
        values = self.product_template_attribute_value_ids.sorted(
            lambda v: (v.attribute_id.sequence, v.attribute_id.id))
        parts = [code] + [(v.product_attribute_value_id.lot_code or '').strip()
                          or re.sub(r'[^0-9A-Za-z]', '', v.name or '').upper() for v in values]
        return '-'.join(p for p in parts if p) + '-'


class IrSequence(models.Model):
    _inherit = 'ir.sequence'

    @api.model
    def _sg_lot_sequence(self, prefix):
        """The lot sequence of a prefix (shared by the variants that give the same), made once"""
        Sequence = self.sudo()
        sequence = Sequence.search([('code', '=', 'stock.lot.variant'), ('prefix', '=', prefix)], limit=1)
        if not sequence:
            sequence = Sequence.create({
                'name': 'Lots %s' % prefix.rstrip('-'), 'code': 'stock.lot.variant', 'prefix': prefix,
                'padding': 5, 'company_id': False,
            })
        return sequence.with_env(self.env)
