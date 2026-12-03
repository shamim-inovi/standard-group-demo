from odoo import api, fields, models
from odoo.tools.translate import LazyTranslate

from .sale_type import SALE_TYPES

_lt = LazyTranslate(__name__)

# Bangladesh registrations, kept as Odoo 20 "additional identifiers" of the partner (the BIN is
# the partner's Tax ID, `vat`, labelled "BIN" for Bangladesh): field name -> identifier key
BD_IDENTIFIER_FIELDS = {
    'bd_tin': 'BD_TIN',
    'bd_bond_license': 'BD_BOND',
    'bd_erc': 'BD_ERC',
    'bd_irc': 'BD_IRC',
}
BD_IDENTIFIERS_METADATA = {
    'BD_TIN': {
        'sequence': 20,
        'label': _lt('TIN'),
        'help': _lt('Bangladesh e-TIN, Taxpayer Identification Number (12 digits).'),
        'placeholder': '123456789012',
        'category': 'TIN',
        'countries': ['BD'],
    },
    'BD_BOND': {
        'sequence': 30,
        'label': _lt('Bond License'),
        'help': _lt('Customs Bond License number (bonded warehouse) of the exporter or deemed exporter.'),
        'placeholder': '123/CUS/SBW/2020',
        'category': 'LICENSE',
        'countries': ['BD'],
    },
    'BD_ERC': {
        'sequence': 31,
        'label': _lt('ERC'),
        'help': _lt('Export Registration Certificate number (CCI&E).'),
        'placeholder': 'RA-0123456',
        'category': 'LICENSE',
        'countries': ['BD'],
    },
    'BD_IRC': {
        'sequence': 32,
        'label': _lt('IRC'),
        'help': _lt('Import Registration Certificate number (CCI&E).'),
        'placeholder': 'BA-0123456',
        'category': 'LICENSE',
        'countries': ['BD'],
    },
}


class ResPartner(models.Model):
    _inherit = 'res.partner'

    bd_tin = fields.Char(string="TIN", compute='_compute_bd_identifiers', inverse='_inverse_bd_identifiers')
    bd_bond_license = fields.Char(string="Bond License No", compute='_compute_bd_identifiers',
                                  inverse='_inverse_bd_identifiers')
    bd_erc = fields.Char(string="ERC No", compute='_compute_bd_identifiers', inverse='_inverse_bd_identifiers')
    bd_irc = fields.Char(string="IRC No", compute='_compute_bd_identifiers', inverse='_inverse_bd_identifiers')

    # the customer (garment factory) as LC applicant
    lc_opening_bank_id = fields.Many2one(
        'res.partner.bank', string="Preferred LC Opening Bank",
        domain="[('partner_id', '=', commercial_partner_id)]",
        help="The customer's bank account at the bank that usually opens their LCs: the default "
             "LC opening bank of their Proforma Invoices.")
    lc_document_ids = fields.Many2many(
        'lc.required.document', 'res_partner_lc_document_rel', 'partner_id', 'document_id',
        string="Default LC Documents",
        help="The documents their LCs usually require: the default of their Proforma Invoices.")
    sale_type = fields.Selection(SALE_TYPES, string="Sale Type",
                                 help="The default Sale Type of their orders")

    def _get_all_additional_identifiers_metadata(self):
        return {**super()._get_all_additional_identifiers_metadata(), **BD_IDENTIFIERS_METADATA}

    @api.depends('additional_identifiers')
    def _compute_bd_identifiers(self):
        for partner in self:
            for fname, key in BD_IDENTIFIER_FIELDS.items():
                partner[fname] = partner._get_additional_identifier(key) or False

    def _inverse_bd_identifiers(self):
        for partner in self:
            for fname, key in BD_IDENTIFIER_FIELDS.items():
                if (partner[fname] or None) != partner._get_additional_identifier(key):
                    partner._set_additional_identifier(key, partner[fname])

    @api.model
    def _commercial_fields(self):
        return super()._commercial_fields() + ['lc_opening_bank_id', 'lc_document_ids', 'sale_type']
