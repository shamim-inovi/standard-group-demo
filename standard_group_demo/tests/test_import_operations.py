from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestImportOperations(TransactionCase):
    """The review of 4 Dec 2026: the import documents per Incoterm and their due dates, the
    landed cost after its bill, the names and numbers"""

    def test_documents_converted(self):
        ship = self.env.ref('standard_group_demo.pkg_picking_type_import_ship')
        names = ship.sg_document_ids.mapped('name')
        self.assertIn('Bill of Lading (B/L)', names)
        insurance = ship.sg_document_ids.filtered(lambda d: d.name.startswith('Marine Insurance'))
        self.assertIn('CFR', insurance.incoterm_ids.mapped('code'))
        self.assertNotIn('CIF', insurance.incoterm_ids.mapped('code'))

    def test_documents_per_incoterm_and_due(self):
        ship = self.env.ref('standard_group_demo.pkg_picking_type_import_ship')
        incoterms = self.env['account.incoterms']
        cif = incoterms.search([('code', '=', 'CIF')], limit=1)
        cfr = incoterms.search([('code', '=', 'CFR')], limit=1)
        vendor = self.env['res.partner'].create({'name': 'Mill'})
        cif_order = self.env['purchase.order'].create({'partner_id': vendor.id, 'incoterm_id': cif.id})
        cfr_order = self.env['purchase.order'].create({'partner_id': vendor.id, 'incoterm_id': cfr.id})
        has_insurance = lambda docs: any(d.name.startswith('Marine Insurance') for d in docs)  # noqa: E731
        self.assertFalse(has_insurance(ship._sg_documents(cif_order)), "CIF: the seller insures")
        self.assertTrue(has_insurance(ship._sg_documents(cfr_order)))
        document = ship.sg_document_ids[:1]
        document.write({'date_reference': 'start', 'days': 3})
        picking = self.env['stock.picking'].new({'picking_type_id': ship.id})
        self.assertEqual(document._deadline(picking, cfr_order), fields.Date.context_today(picking) + timedelta(days=3))

    def test_landed_cost_after_bill(self):
        service = self.env['product.product'].create({'name': 'C&F', 'type': 'service', 'landed_cost_ok': True})
        vendor = self.env['res.partner'].create({'name': 'C&F Agent'})
        bill = self.env['account.move'].create({
            'move_type': 'in_invoice', 'partner_id': vendor.id, 'invoice_date': fields.Date.today(),
            'invoice_line_ids': [Command.create({'product_id': service.id, 'price_unit': 100, 'is_landed_costs_line': True})],
        })
        cost = self.env['stock.landed.cost'].create({
            'vendor_bill_id': bill.id,
            'cost_lines': [Command.create({'product_id': service.id, 'price_unit': 100, 'split_method': 'equal'})],
        })
        with self.assertRaises(UserError):
            cost.button_validate()

    def test_names_and_numbers(self):
        company = self.env.ref('base.main_company')
        self.assertNotIn(self.env.ref('stock.warehouse0').name, ('My Company', 'YourCompany'))
        sequence = self.env['ir.sequence'].search([('code', '=', 'stock.landed.cost')], limit=1)
        self.assertTrue(sequence.prefix.startswith('LDC/'))
        self.assertNotIn('Standard Group', str(company.invoice_terms or ''))
