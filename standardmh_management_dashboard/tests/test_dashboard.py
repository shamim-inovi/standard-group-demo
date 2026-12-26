import json
from datetime import timedelta

from odoo import fields
from odoo.fields import Command
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestManagementDashboard(TransactionCase):
    """FR-57: the management dashboard's spreadsheet and the fields it reads"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.context_today(cls.env['sale.order'])
        cls.dashboard = cls.env.ref('standardmh_management_dashboard.dashboard_management')
        cls.data = json.loads(bytes(cls.dashboard.spreadsheet_binary_data))

    def test_spreadsheet_fields_exist(self):
        # in test mode the spreadsheet mixin checks every model and field of the pivots and lists
        self.dashboard._check_spreadsheet_data()
        self.assertTrue(self.dashboard.is_published)
        self.assertIn(self.env.ref('purchase.group_purchase_manager'), self.dashboard.group_ids)

    def test_pivots_and_lists_run(self):
        """Every pivot and list of the spreadsheet runs on the server as the dashboard asks it"""
        for pivot in self.data['pivots'].values():
            Model = self.env[pivot['model']]
            aggregates = [m['id'] if m['fieldName'] != '__count' else '__count' for m in pivot['measures']]
            Model._read_group(pivot['domain'], [r['fieldName'] for r in pivot['rows']], aggregates)
        for lst in self.data['lists'].values():
            Model = self.env[lst['model']]
            order = ', '.join('%s %s' % (o['name'], 'asc' if o['asc'] else 'desc') for o in lst['orderBy'])
            Model.search(lst['domain'], order=order, limit=5).read([c['name'] for c in lst['columns']])

    def test_scorecards_read_kpis(self):
        kpis = next(sheet for sheet in self.data['sheets'] if sheet['name'] == 'KPIs')
        scorecards = [f for f in self.data['sheets'][0]['figures'] if f['data'].get('type') == 'scorecard']
        self.assertEqual(len(scorecards), 12)
        for card in scorecards:
            cell = card['data']['keyValue'].split('!')[1]
            self.assertIn(cell, kpis['cells'], card['data']['title']['text'])
        claims = [c for c in scorecards if c['data']['title']['text'].startswith('Open Claims')]
        self.assertTrue(all('PIVOT.VALUE(9,' in kpis['cells'][c['data']['keyValue'].split('!')[1]] for c in claims))

    def test_scorecards_open_records(self):
        """Every scorecard is linked to a list of the spreadsheet: a click opens its records"""
        scorecards = [f for f in self.data['sheets'][0]['figures'] if f['data'].get('type') == 'scorecard']
        links = self.data['odooLinkReferences']
        for card in scorecards:
            link = links.get(card['data']['chartId'])
            self.assertTrue(link, card['data']['title']['text'])
            self.assertEqual(link['type'], 'dataSource')
            self.assertIn(link['dataSourceCoreId'], self.data['lists'])
        for lst in self.data['lists'].values():
            if lst.get('actionXmlId'):
                action = self.env.ref(lst['actionXmlId'])
                self.assertEqual(action.res_model, lst['model'], lst['actionXmlId'])

    def test_filters_match_fields(self):
        """Each filter's field exists on the data it applies to, and filters the records"""
        filters = {f['id']: f for f in self.data['globalFilters']}
        self.assertEqual(len(filters), 5)
        sources = list(self.data['pivots'].values()) + list(self.data['lists'].values())
        for figure in self.data['sheets'][0]['figures']:
            for chart_id, matching in figure['data'].get('fieldMatching', {}).items():
                chart = figure['data']['chartDefinitions'][chart_id]
                sources.append({'model': chart['dataSource']['metaData']['resModel'], 'fieldMatching': matching})
        for source in sources:
            Model = self.env[source['model']]
            for filter_id, match in source['fieldMatching'].items():
                self.assertIn(filter_id, filters)
                fields_ = Model._fields
                field = None
                for name in match['chain'].split('.'):
                    field = fields_[name]
                    if field.relational:
                        fields_ = self.env[field.comodel_name]._fields
                if filters[filter_id]['type'] == 'relation':
                    self.assertEqual(field.comodel_name, filters[filter_id]['modelName'], match['chain'])
                    Model.search_count([(match['chain'], 'in', [1])])
                else:
                    self.assertEqual(field.type, match['type'], match['chain'])
                    Model.search_count([(match['chain'], '>=', '2026-01-01')])

    def test_matures_soon(self):
        partner = self.env['res.partner'].create({'name': 'Rupsha Test'})
        ExportLc = self.env['sale.export.lc']
        lcs = ExportLc
        for days in (10, 40, None):
            order = self.env['sale.order'].create({'partner_id': partner.id})
            lc = ExportLc._open_for(order)
            lc.lc_number = 'BTB-%s' % days
            lc.maturity_date = self.today + timedelta(days=days) if days is not None else False
            lcs |= lc
        soon, later, none = lcs
        self.assertTrue(soon.sg_matures_soon)
        self.assertFalse(later.sg_matures_soon)
        self.assertEqual(ExportLc.search([('id', 'in', lcs.ids), ('sg_matures_soon', '=', True)]), soon)
        self.assertEqual(ExportLc.search([('id', 'in', lcs.ids), ('sg_matures_soon', '=', False)]), later | none)
        self.env['purchase.import.lc'].search_count([('sg_matures_soon', '=', True)])

    def test_export_lc_counted_once(self):
        """An LC for two orders: its value once in the Open Export LCs card"""
        partner = self.env['res.partner'].create({'name': 'Rupsha Test'})
        product = self.env['product.product'].create({'name': 'Carton Test', 'type': 'consu'})
        orders = self.env['sale.order'].create([{
            'partner_id': partner.id,
            'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': 10, 'price_unit': 100})],
        } for __ in range(2)])
        lc = self.env['sale.export.lc']._open_for(orders)
        lc.write({'lc_number': 'BTB-ONCE', 'amount': 2000})
        orders.action_confirm()
        pivot = self.data['pivots']['2']
        self.assertEqual(pivot['model'], 'sale.export.lc')
        count, amount = lc._read_group([('id', '=', lc.id), *pivot['domain']], [], ['__count', 'amount:sum'])[0]
        self.assertEqual((count, amount), (1, 2000))

    def test_bond_low_balance(self):
        kg = self.env.ref('uom.product_uom_kgm')
        license = self.env['bond.license'].create({
            'name': 'BL-DASH-1', 'date_start': self.today - timedelta(days=10),
            'date_end': self.today + timedelta(days=300),
            'line_ids': [Command.create({'name': 'Liner', 'uom_id': kg.id, 'permitted_qty': 1000}),
                         Command.create({'name': 'Fluting', 'uom_id': kg.id, 'permitted_qty': 1000})],
        })
        liner, fluting = license.line_ids
        self.env['bond.license.deduction'].create({'line_id': liner.id, 'type': 'adjustment', 'qty': 950, 'reason': 'Test'})
        self.env['bond.license.deduction'].create({'line_id': fluting.id, 'type': 'adjustment', 'qty': 500, 'reason': 'Test'})
        self.assertTrue(liner.sg_low_balance, "5 % left, under 10 %")
        self.assertFalse(fluting.sg_low_balance)
        Line = self.env['bond.license.line']
        self.assertEqual(Line.search([('license_id', '=', license.id), ('sg_low_balance', '=', True)]), liner)
        self.assertEqual(Line.search([('license_id', '=', license.id), ('sg_low_balance', '=', False)]), fluting)

    def test_price_vs_cs(self):
        self.env['supplies.cs.approver'].search([]).active = False
        category = self.env['product.category'].create({'name': 'Kraft Dash'})
        product = self.env['product.product'].create({'name': 'Liner Dash', 'categ_id': category.id})
        vendors = self.env['res.partner'].create([
            {'name': 'Mill Low', 'supplier_rank': 1}, {'name': 'Mill High', 'supplier_rank': 1}])
        rfp = self.env['supplies.rfp'].create({
            'product_category_id': category.id,
            'product_line_ids': [Command.create({'product_id': product.id, 'product_qty': 10})],
        })
        cheap, dear = self.env['purchase.order'].create([{
            'partner_id': vendor.id, 'rfp_id': rfp.id,
            'order_line': [Command.create({'product_id': product.id, 'product_qty': 10, 'price_unit': price})],
        } for vendor, price in zip(vendors, (90, 95))])
        cs = self.env['supplies.cs'].create({'rfp_id': rfp.id, 'version': 1, 'state': 'approved',
                                             'order_ids': [Command.set((cheap | dear).ids)]})
        self.assertFalse(dear.sg_cs_l1_amount, "not confirmed yet")
        dear.button_confirm()
        self.assertEqual(dear.state, 'purchase')
        self.assertEqual(dear.sg_cs_id, cs)
        self.assertAlmostEqual(dear.sg_cs_l1_amount, cheap.amount_landed_cc, places=2)
        self.assertAlmostEqual(dear.sg_price_vs_l1_pct, round(100 * (95 - 90) / 90, 2), places=2)
        self.assertEqual(dear.sg_is_l1, 0)
        cheap.button_confirm()
        self.assertEqual(cheap.sg_is_l1, 1)
        self.assertEqual(cheap.sg_price_vs_l1_pct, 0)
