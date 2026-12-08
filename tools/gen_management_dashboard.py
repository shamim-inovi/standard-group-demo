#!/usr/bin/env python3
"""Writes standardmh_management_dashboard/data/files/management_dashboard.json, the spreadsheet
of the StandardMH management dashboard (Odoo's Dashboards app). Edit this script, not the JSON,
then run it: python3 tools/gen_management_dashboard.py

Sheets: Dashboard (scorecards and carousels), KPIs (the scorecards' values) and one sheet per
table. Amounts in the company currency (BDT): sum_currency converts each record's currency.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'standardmh_management_dashboard', 'data', 'files', 'management_dashboard.json')

TEAL = '#01666B'
OPEN_EXPORT = [['btb_lc_number', '!=', False], ['export_status', '!=', 'paid'], ['state', '=', 'sale']]
OPEN_IMPORT = [['state', 'in', ['opened', 'docs_received', 'accepted']]]
ACTIVE_BOND = [['license_id.state', '=', 'active']]
CS_ORDERS = [['sg_cs_id', '!=', False], ['state', 'in', ['purchase', 'done']]]
PIPELINE = [['type', '=', 'opportunity'], ['won_status', '=', 'pending']]


def measure(field, aggregator):
    return {'id': '%s:%s' % (field, aggregator), 'fieldName': field, 'aggregator': aggregator}


COUNT = {'id': '__count', 'fieldName': '__count'}


def pivot(pid, name, model, domain, measures, rows=()):
    return {
        'type': 'ODOO', 'id': pid, 'formulaId': pid, 'name': name, 'model': model, 'domain': domain,
        'context': {}, 'measures': measures, 'columns': [], 'rows': [{'fieldName': r} for r in rows],
        'sortedColumn': None, 'fieldMatching': {},
    }


def odoo_list(lid, name, model, domain, columns, order):
    return {
        'id': lid, 'name': name, 'model': model, 'domain': domain, 'context': {},
        'columns': [{'name': c} for c in columns], 'orderBy': [{'name': f, 'asc': asc} for f, asc in order],
        'fieldMatching': {}, 'translateHeaders': True,
    }


PIVOTS = {p['id']: p for p in [
    pivot('1', "Pipeline by Stage", 'crm.lead', PIPELINE,
          [COUNT, measure('expected_revenue', 'sum')], rows=['stage_id']),
    pivot('2', "Open Export LCs", 'sale.order', OPEN_EXPORT, [COUNT, measure('btb_lc_amount', 'sum_currency')]),
    pivot('3', "Export LCs Maturing", 'sale.order', OPEN_EXPORT + [['sg_matures_soon', '=', True]],
          [COUNT, measure('btb_lc_amount', 'sum_currency')]),
    pivot('4', "Open Import LCs", 'purchase.import.lc', OPEN_IMPORT, [COUNT, measure('amount', 'sum_currency')]),
    pivot('5', "Import LCs Maturing", 'purchase.import.lc', OPEN_IMPORT + [['sg_matures_soon', '=', True]],
          [COUNT, measure('amount', 'sum_currency')]),
    pivot('6', "Bond Items Low Balance", 'bond.license.line', ACTIVE_BOND + [['sg_low_balance', '=', True]],
          [COUNT]),
    pivot('7', "Price vs CS by Vendor", 'purchase.order', CS_ORDERS,
          [COUNT, measure('sg_is_l1', 'sum'), measure('sg_price_vs_l1_pct', 'avg')], rows=['partner_id']),
    pivot('8', "On-Time Delivery", 'vendor.delay.report', [['qty_total', '>', 0]], [measure('on_time_rate', 'sum')]),
]}

LISTS = {lst['id']: lst for lst in [
    odoo_list('1', "Export LCs Maturing in 30 Days", 'sale.order', OPEN_EXPORT + [['sg_matures_soon', '=', True]],
              ['name', 'partner_id', 'btb_lc_number', 'btb_lc_amount', 'maturity_date', 'export_status'],
              [('maturity_date', True)]),
    odoo_list('2', "Import LCs Maturing in 30 Days", 'purchase.import.lc', OPEN_IMPORT + [['sg_matures_soon', '=', True]],
              ['name', 'partner_id', 'lc_number', 'amount', 'maturity_date', 'state'], [('maturity_date', True)]),
    odoo_list('3', "Bond Licence Balances", 'bond.license.line', ACTIVE_BOND,
              ['license_id', 'name', 'uom_id', 'permitted_qty', 'used_qty', 'remaining_qty', 'remaining_pct',
               'sg_low_balance'],
              [('remaining_pct', True)]),
]}

# KPIs sheet: label in A, value in B, the scorecard reads B
def value(pid, measure_id):
    """The pivot's value, 0 when it has no record (PIVOT.VALUE is empty then)"""
    v = 'PIVOT.VALUE(%s,"%s")' % (pid, measure_id)
    return 'IF(ISNUMBER(%s),%s,0)' % (v, v)


# KPIs sheet: title in A, value in B (the scorecard's key value), note in C (its description)
KPIS = [
    ("Open Pipeline", '=' + value(1, 'expected_revenue:sum'), '#,##0', "expected revenue, BDT"),
    ("Open Opportunities", '=' + value(1, '__count'), '0', "pending opportunities"),
    ("Open Export LCs", '=' + value(2, 'btb_lc_amount:sum_currency'), '#,##0', "not paid yet, BDT"),
    ("Export LCs Due in 30d", '=' + value(3, 'btb_lc_amount:sum_currency'), '#,##0', "maturing, BDT"),
    ("Open Import LCs", '=' + value(4, 'amount:sum_currency'), '#,##0', "opened, not paid, BDT"),
    ("Import LCs Due in 30d", '=' + value(5, 'amount:sum_currency'), '#,##0', "maturing, BDT"),
    ("Bond Items Low", '=' + value(6, '__count'), '0', "under the low balance %"),
    ("Supplier On-Time", '=' + value(8, 'on_time_rate:sum') + '/100', '0%', "quantity on time"),
    ("Price vs CS L1", '=' + value(7, 'sg_price_vs_l1_pct:avg') + '/100', '0.0%', "above the lowest offer"),
    ("Orders to L1", '=%s&" of "&%s' % (value(7, 'sg_is_l1:sum'), value(7, '__count')), None,
     "confirmed after a CS"),
    # no claim model yet (NEW-05): 0, to be replaced by a pivot on the claim model when it exists
    ("Open Claims", '=0', '0', "claims not installed yet"),
    ("Open Claims Value", '=0', '#,##0', "claims not installed yet"),
]


def scorecard(idx, x, y):
    title = KPIS[idx][0]
    data = {
        'type': 'scorecard', 'title': {'text': title, 'bold': True, 'color': TEAL, 'align': 'left'},
        'keyValue': 'KPIs!B%d' % (idx + 2), 'baselineMode': 'text', 'baseline': 'KPIs!C%d' % (idx + 2),
        'baselineColorUp': '#434343', 'baselineColorDown': '#434343', 'background': '', 'humanize': True,
        'chartId': 'kpi-%d' % idx,
    }
    return {'id': 'kpi-%d' % idx, 'tag': 'chart', 'width': 242, 'height': 107, 'col': 0, 'row': 0,
            'offset': {'x': x, 'y': y}, 'data': data}


def carousel(fid, title, x, y, width, items, charts=None):
    return {
        'id': fid, 'tag': 'carousel', 'col': 0, 'row': 0, 'offset': {'x': x, 'y': y}, 'width': width, 'height': 412,
        'data': {'title': {'text': title, 'bold': True, 'fontSize': 21, 'color': TEAL},
                 'chartDefinitions': charts or {}, 'items': items, 'fieldMatching': {}},
    }


def data_view(sheet_id, rows, cols, title="Table"):
    return {'type': 'carouselDataView', 'title': title,
            'rangeData': {'_sheetId': sheet_id, '_zone': {'top': 0, 'left': 0, 'bottom': rows, 'right': cols - 1}}}


def odoo_bar(model, measure_name, group_by, domain, x_title, y_title):
    return {
        'type': 'bar', 'title': {'text': ''}, 'legendPosition': 'none', 'humanize': True, 'stacked': False,
        'axesDesign': {'x': {'title': {'text': x_title}}, 'y': {'title': {'text': y_title}}},
        'dataSource': {
            'type': 'odoo',
            'metaData': {'groupBy': [group_by], 'measure': measure_name, 'order': 'DESC', 'resModel': model,
                         'mode': 'bar'},
            'searchParams': {'comparison': None, 'context': {}, 'domain': domain, 'groupBy': [group_by],
                             'orderBy': []},
        },
        'dataSetStyles': {},
    }


def table_sheet(sheet_id, name, formula, cols):
    return {
        'id': sheet_id, 'name': name, 'colNumber': 26, 'rowNumber': 120, 'rows': {},
        'cols': {str(i): {'size': 130} for i in range(cols)}, 'merges': [], 'cells': {'A1': formula},
        'styles': {}, 'formats': {}, 'borders': {}, 'conditionalFormats': [], 'dataValidationRules': [],
        'figures': [], 'tables': [], 'areGridLinesVisible': True, 'isVisible': True,
        'panes': {'xSplit': 0, 'ySplit': 1}, 'headerGroups': {'ROW': [], 'COL': []}, 'comments': {},
    }


def build():
    kpi_cells = {'A1': '=_t("KPI")', 'B1': '=_t("Value")', 'C1': '=_t("Note")'}
    kpi_formats = {}
    for i, (label, formula, fmt, note) in enumerate(KPIS):
        row = i + 2
        kpi_cells['A%d' % row] = '=_t("%s")' % label
        kpi_cells['B%d' % row] = formula
        kpi_cells['C%d' % row] = '=_t("%s")' % note
        if fmt:
            kpi_formats['B%d' % row] = fmt
    formats, cell_formats = {}, {}
    for cell, fmt in kpi_formats.items():
        key = formats.setdefault(fmt, str(len(formats) + 1))
        cell_formats[cell] = int(key)
    kpi_sheet = table_sheet('kpis', 'KPIs', '', 3)
    kpi_sheet.update(cells=kpi_cells, formats=cell_formats, panes={'xSplit': 0, 'ySplit': 1})
    kpi_sheet['cols'] = {'0': {'size': 220}, '1': {'size': 140}, '2': {'size': 260}}

    sheets_tables = [
        table_sheet('pipeline', 'Pipeline by Stage', '=PIVOT(1)', 3),
        table_sheet('export_lcs', 'Export LCs Maturing', '=ODOO.LIST(1,50)', 6),
        table_sheet('import_lcs', 'Import LCs Maturing', '=ODOO.LIST(2,50)', 6),
        table_sheet('bond', 'Bond Licence Balances', '=ODOO.LIST(3,100)', 8),
        table_sheet('price_cs', 'Price vs CS', '=PIVOT(7)', 4),
    ]

    positions = [(0, 11), (252, 11), (504, 11), (756, 11), (0, 128), (252, 128), (504, 128), (756, 128),
                 (0, 245), (252, 245), (504, 245), (756, 245)]
    figures = [scorecard(i, x, y) for i, (x, y) in enumerate(positions)]
    figures += [
        carousel('car-pipeline', "Sales Pipeline by Stage", 0, 362, 1000, [
            {'type': 'chart', 'chartId': 'chart-pipeline', 'title': "Graph"},
            data_view('pipeline', 20, 3),
        ], charts={'chart-pipeline': odoo_bar('crm.lead', 'expected_revenue', 'stage_id', PIPELINE,
                                               "Stage", "Expected Revenue")}),
        carousel('car-export', "Export LCs Due in 30 Days", 0, 784, 495, [data_view('export_lcs', 50, 6)]),
        carousel('car-import', "Import LCs Due in 30 Days", 505, 784, 495, [data_view('import_lcs', 50, 6)]),
        carousel('car-bond', "Bond Licence Balances", 0, 1206, 1000, [data_view('bond', 100, 8)]),
        carousel('car-ontime', "Supplier On-Time %", 0, 1628, 495, [
            {'type': 'chart', 'chartId': 'chart-ontime', 'title': "Graph"},
        ], charts={'chart-ontime': odoo_bar('vendor.delay.report', 'on_time_rate', 'partner_id',
                                            [['qty_total', '>', 0]], "Vendor", "On-Time %")}),
        carousel('car-price', "Price vs CS (L1)", 505, 1628, 495,
                 [data_view('price_cs', 30, 4)]),
    ]
    dashboard = table_sheet('dashboard_sheet_id', 'Dashboard', '', 10)
    dashboard.update(cells={}, figures=figures, rowNumber=150, cols={'0': {'size': 136}}, backgroundColor='#F9FAFB',
                     panes={'xSplit': 0, 'ySplit': 0})

    return {
        'version': '19.3.10',
        'sheets': [dashboard, kpi_sheet] + sheets_tables,
        'styles': {}, 'formats': {key: fmt for fmt, key in formats.items()}, 'borders': {},
        'revisionId': 'START_REVISION', 'uniqueFigureIds': True,
        'settings': {'locale': {'name': 'English (US)', 'code': 'en_US', 'thousandsSeparator': ',',
                                'decimalSeparator': '.', 'dateFormat': 'mm/dd/yyyy', 'timeFormat': 'hh:mm:ss',
                                'formulaArgSeparator': ',', 'weekStart': 7}},
        'pivots': PIVOTS, 'pivotNextId': len(PIVOTS) + 1, 'lists': LISTS, 'listNextId': len(LISTS) + 1,
        'customTableStyles': {}, 'namedRanges': [], 'globalFilters': [], 'odooLinkReferences': {},
    }


if __name__ == '__main__':
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(build(), f, indent=1, ensure_ascii=False)
        f.write('\n')
    print("written", os.path.relpath(OUT))
