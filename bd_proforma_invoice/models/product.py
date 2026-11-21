from odoo import api, fields, models

CARTON_PLY = [('2', "2 ply"), ('3', "3 ply"), ('5', "5 ply"), ('7', "7 ply")]
CARTON_FIELDS = ['carton_length', 'carton_width', 'carton_height', 'carton_ply', 'carton_paper',
                 'carton_print_colors']


class ProductProduct(models.Model):
    """The carton specification belongs to the variant: one carton template has its sizes, plies
    and paper grades as variants. On the template it is shown for a single-variant product (as
    Odoo does with the HS code)."""
    _inherit = 'product.product'

    carton_length = fields.Integer(string="Length (mm)")
    carton_width = fields.Integer(string="Width (mm)")
    carton_height = fields.Integer(string="Height (mm)")
    carton_ply = fields.Selection(CARTON_PLY, string="Ply")
    carton_paper = fields.Char(string="Paper / GSM", help="e.g. Kraft liner 150 GSM, fluting 100 GSM")
    carton_print_colors = fields.Integer(string="Print Colours", help="0 for plain (unprinted) cartons")
    carton_spec = fields.Char(string="Carton Specification", compute='_compute_carton_spec',
                              help="Built from the carton fields: added to the description of the sales lines.")

    @api.depends(*CARTON_FIELDS)
    def _compute_carton_spec(self):
        for product in self:
            product.carton_spec = product._get_carton_spec()

    def _get_carton_spec(self):
        self.ensure_one()
        parts = []
        if self.carton_length and self.carton_width and self.carton_height:
            parts.append(self.env._("Size %(l)s x %(w)s x %(h)s mm (L x W x H)",
                                    l=self.carton_length, w=self.carton_width, h=self.carton_height))
        if self.carton_ply:
            parts.append(dict(self._fields['carton_ply']._description_selection(self.env))[self.carton_ply])
        if self.carton_paper:
            parts.append(self.env._("Paper: %s", self.carton_paper))
        if self.carton_print_colors:
            parts.append(self.env._("%s colour print", self.carton_print_colors))
        elif parts:
            parts.append(self.env._("plain (no print)"))
        return ', '.join(parts)


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    carton_length = fields.Integer(string="Length (mm)", compute='_compute_carton_fields', inverse='_inverse_carton_length')
    carton_width = fields.Integer(string="Width (mm)", compute='_compute_carton_fields', inverse='_inverse_carton_width')
    carton_height = fields.Integer(string="Height (mm)", compute='_compute_carton_fields', inverse='_inverse_carton_height')
    carton_ply = fields.Selection(CARTON_PLY, string="Ply", compute='_compute_carton_fields', inverse='_inverse_carton_ply')
    carton_paper = fields.Char(string="Paper / GSM", compute='_compute_carton_fields', inverse='_inverse_carton_paper',
                               help="e.g. Kraft liner 150 GSM, fluting 100 GSM")
    carton_print_colors = fields.Integer(string="Print Colours", compute='_compute_carton_fields',
                                         inverse='_inverse_carton_print_colors',
                                         help="0 for plain (unprinted) cartons")

    # the computed fields are only filled in when there is one variant
    @api.depends(*('product_variant_ids.%s' % f for f in CARTON_FIELDS))
    def _compute_carton_fields(self):
        for template in self:
            variant = template.product_variant_id if template.product_variant_count == 1 else self.env['product.product']
            for fname in CARTON_FIELDS:
                template[fname] = variant[fname] if variant else False

    def _inverse_carton_length(self):
        self._set_product_variant_field('carton_length')

    def _inverse_carton_width(self):
        self._set_product_variant_field('carton_width')

    def _inverse_carton_height(self):
        self._set_product_variant_field('carton_height')

    def _inverse_carton_ply(self):
        self._set_product_variant_field('carton_ply')

    def _inverse_carton_paper(self):
        self._set_product_variant_field('carton_paper')

    def _inverse_carton_print_colors(self):
        self._set_product_variant_field('carton_print_colors')

    def _get_related_fields_variant_template(self):
        # given on create, before the variant exists: written to it once created
        return super()._get_related_fields_variant_template() + CARTON_FIELDS
