"""Generate data/pkg_carton_data.xml and static/img/carton/*.png for the carton variants.

The BoM formula is also in carton_estimation/models/carton_formula.py (the quotation's Estimation):
keep both alike.

usage (from the repo root, needs Pillow):
    ../../../venv/odoo-20/bin/python tools/gen_cartons.py standard_group_demo
"""
import os
import sys

from PIL import Image, ImageDraw

MOD = sys.argv[1]
IMG_DIR = os.path.join(MOD, 'static/img/carton')
os.makedirs(IMG_DIR, exist_ok=True)

PLIES = [3]
SIZES = [  # key, L, W, H (mm, inside)
    ('s', 300, 200, 200),
]
# attribute values kept for the Estimation (and the earlier variants): only those above make variants
PLY_VALUES = [3, 5, 7]
SIZE_VALUES = SIZES + [('m', 400, 300, 300), ('l', 500, 400, 400)]
GRADES = [  # key, label, liner gsm, fluting gsm, liner cost/kg, fluting cost/kg
    ('std', 'Standard (L150/F100)', 150, 100, 92, 70),
    ('hvy', 'Heavy (L200/F120)', 200, 120, 96, 74),
]
TAKE_UP = 1.45        # fluting paper per m2 of board (the waves)
STARCH_KG_M2 = 0.010  # per glue line
COSTS = {'starch': 75, 'ink': 480, 'wire': 165}
MARGIN = 1.5
USD_RATE = 122        # BDT per USD (standard_group_demo/hooks.py): the carton prices are in USD (deemed export)
SCRAP_PRICE = 25      # BDT per kg of waste kraft (paper trim sold to recyclers)
SCRAP_CODE = 'FG-SCRAP-PAPER'
DECKLES = [('42"', 1067, 42), ('48"', 1219, 48), ('54"', 1372, 54)]  # name, width mm, xml id
CARTON_DECKLE = '42"'  # the reel width of the cartons' BoMs (the Estimation compares them all)
MIN_EDGE_TRIM = 30    # mm, both edges together: the least the corrugator trims off a reel
SLOT_WIDTH = 8        # mm, the 6 slots between the flaps
JOINT = 35            # mm, glue/stitch tab
# operations, per BoM (100 cartons), one per work center (data/pkg_workcenter_data.xml)
CORRUGATOR_SPEED = 50   # m of board a minute
PRINTER_SPEED = 60      # sheets (blanks) a minute
STITCH_SPEED = 10       # cartons a minute
BUNDLE = 25             # cartons a bundle, one minute each
HS_CODE = '4819.10.00'  # cartons, boxes and cases, of corrugated paper or paperboard


def cutting(w_blank, deckle):
    """Blanks across one reel width (the W + H side runs across, flutes vertical in the box)."""
    ups = (deckle - MIN_EDGE_TRIM) // w_blank
    trim = deckle - ups * w_blank
    return ups, trim, trim / deckle


def draw(path, ply, size, grade_key):
    key, L, W, H = size
    scale = {'s': 0.78, 'm': 0.9, 'l': 1.0}[key]
    im = Image.new('RGB', (800, 800), 'white')
    d = ImageDraw.Draw(im)
    tone = {'std': 0, 'hvy': -18}[grade_key]
    kraft = tuple(c + tone for c in (196, 154, 108))
    side = tuple(c + tone for c in (170, 128, 84))
    top = tuple(c + tone for c in (214, 176, 130))
    edge = (110, 78, 48)
    fw, fh = int(330 * scale), int(340 * scale)
    dx, dy = int(190 * scale), int(-110 * scale)
    fx0 = (800 - fw - dx) // 2
    fy1 = 660
    fx1, fy0 = fx0 + fw, fy1 - fh
    front = [(fx0, fy0), (fx1, fy0), (fx1, fy1), (fx0, fy1)]
    right = [(fx1, fy0), (fx1 + dx, fy0 + dy), (fx1 + dx, fy1 + dy), (fx1, fy1)]
    topf = [(fx0, fy0), (fx0 + dx, fy0 + dy), (fx1 + dx, fy0 + dy), (fx1, fy0)]
    # thicker edge = more plies
    width = {3: 3, 5: 6, 7: 9}[ply]
    for poly, c in ((front, kraft), (right, side), (topf, top)):
        d.polygon(poly, fill=c, outline=edge, width=width)
    mx = (fx0 + fx1) // 2
    d.line([(mx, fy0), (mx + dx, fy0 + dy)], fill=edge, width=4)
    for i in range(4):
        y = fy0 + int(fh * (0.15 + i * 0.23))
        d.line([(fx1 + 18, y - 10), (fx1 + 18, y + 10)], fill=(120, 120, 130), width=5)
    # black flexo print
    d.rectangle([fx0 + 22, fy0 + int(fh * 0.3), fx1 - 22, fy0 + int(fh * 0.72)], outline=(30, 30, 30), width=5)
    d.text((fx0 + 40, fy0 + int(fh * 0.36)), "STANDARD GROUP", fill=(30, 30, 30), font_size=int(24 * scale))
    d.text((fx0 + 40, fy0 + int(fh * 0.50)), "%d PLY  %dx%dx%d" % (ply, L / 10, W / 10, H / 10), fill=(30, 30, 30), font_size=int(22 * scale))
    # caption under the box
    cap = "%d Ply  |  %dx%dx%d mm  |  %s" % (ply, L, W, H, 'Standard' if grade_key == 'std' else 'Heavy')
    d.text((400, 730), cap, fill=(60, 60, 60), font_size=26, anchor='mm')
    im.save(path)


def draw_scrap(path):
    im = Image.new('RGB', (800, 800), 'white')
    d = ImageDraw.Draw(im)
    # a bale of trim strips: kraft strips stacked, two steel straps
    for i in range(16):
        y = 230 + i * 22
        tone = 150 + (i * 37) % 60
        d.rounded_rectangle([170 + (i * 13) % 30, y, 630 - (i * 17) % 40, y + 18], radius=8,
                            fill=(tone + 40, tone, tone - 50), outline=(110, 78, 48), width=2)
    for x in (300, 500):
        d.rectangle([x, 215, x + 14, 600], fill=(120, 120, 130))
    d.text((400, 680), "Paper Trim Waste  |  sold by kg", fill=(60, 60, 60), font_size=30, anchor='mm')
    im.save(path)


def r2(x):
    return round(x + 1e-9, 2)


variants = []
for ply in PLIES:
    n_liner, n_flute = (ply + 1) // 2, (ply - 1) // 2
    for size in SIZES:
        key, L, W, H = size
        blank = (2 * (L + W) + JOINT) * (H + W) / 1e6  # m2 per carton
        # the reel width: CARTON_DECKLE (W + H runs across the reel, flutes vertical)
        cuts = {dn: cutting(W + H, d) for dn, d, _x in DECKLES}
        deckle_name, deckle_mm, deckle_x = next(d for d in DECKLES if d[0] == CARTON_DECKLE)
        ups, trim_mm, trim = cuts[deckle_name]
        area = blank / (1 - trim)  # m2 of board run on the corrugator per carton, trim included
        for gk, glabel, lg, fg, lc, fc in GRADES:
            per100 = {
                'liner': r2(100 * area * n_liner * lg / 1000),
                'flute': r2(100 * area * n_flute * fg / 1000 * TAKE_UP),
                'starch': r2(100 * area * n_flute * 2 * STARCH_KG_M2),
                'ink': r2(100 * 0.002 * blank / 0.861),  # printed: no trim
                'wire': r2(100 * 0.001 * H / 100),
            }
            cost = (per100['liner'] * lc + per100['flute'] * fc + per100['starch'] * COSTS['starch']
                    + per100['ink'] * COSTS['ink'] + per100['wire'] * COSTS['wire']) / 100
            board_gsm = n_liner * lg + n_flute * fg * TAKE_UP + n_flute * 2 * STARCH_KG_M2 * 1000
            slot_waste = (6 * SLOT_WIDTH * W / 2 + 2 * JOINT * W / 2) / 1e6  # m2, cut out at the slotter
            weight = (blank - slot_waste) * board_gsm / 1000 + per100['ink'] / 100 + per100['wire'] / 100
            trim_kg = (area - blank) * board_gsm / 1000
            slot_kg = slot_waste * board_gsm / 1000
            scrap100 = r2(100 * (trim_kg + slot_kg))
            # by-product cost share = the scrap's resale value, as a % of the MO's material cost
            cost_share = round(scrap100 * SCRAP_PRICE / (cost * 100) * 100, 2)
            net_cost = cost * (1 - cost_share / 100)
            vid = 'pkg_carton_%dp_%s_%s' % (ply, key, gk)
            img = 'carton_%dp_%s_%s.png' % (ply, key, gk)
            draw(os.path.join(IMG_DIR, img), ply, size, gk)
            variants.append(dict(
                id=vid, ply=ply, size=key, grade=gk, L=L, W=W, H=H, lg=lg, fg=fg, area=area, img=img,
                code='FG-CTN-%dP-%02d%02d%02d-%s' % (ply, L // 10, W // 10, H // 10, gk.upper()),
                per100=per100, cost=net_cost, gross_cost=cost, price=round(net_cost * MARGIN),
                scrap100=scrap100, cost_share=cost_share,
                board_gsm=board_gsm, blank=blank, slot_waste=slot_waste, weight=weight,
                volume=L * W * H / 1e9, cuts=cuts, deckle=deckle_name, deckle_x=deckle_x, ups=ups,
                trim_mm=trim_mm, trim=trim, trim_kg=trim_kg, slot_kg=slot_kg,
            ))

draw_scrap(os.path.join(IMG_DIR, 'paper_trim_waste.png'))

X = []
w = X.append
w('''<?xml version="1.0" encoding="utf-8"?>
<odoo>
    <!-- Carton Box: the finished good, one template with variants, one BoM per variant.
         Generated by tools/gen_cartons.py: change the script, not this file.

         Variants: 2, 3 Ply 300x200x200 mm in two paper grades (more come from the quotation's
         Estimation, one at a time).
         - Ply: 3 ply = 2 liners + 1 fluting (5 ply = 3 + 2, 7 ply = 4 + 3: values for the Estimation)
         - Size: inside L x W x H (mm), regular slotted carton (RSC), 1-colour print, stitched
         - Paper Grade: Standard = liner 150 + fluting 100 GSM, Heavy = liner 200 + fluting 120 GSM

         BoM per 100 cartons (kg quantities keep 2 decimals). Paper from 42" reels; the W + H side
         of the blank (400 mm) runs across the reel (flutes vertical in the box), at least 30 mm
         trimmed off the edges: 2 blanks across, trim 267 mm = 25.0 %.
         - board per carton = (2 x (L + W) + 35 mm joint) x (H + W) / (1 - trim)
         - liner  = board x number of liners x liner GSM
         - fluting = board x number of flutings x fluting GSM x 1.45 (take-up of the waves)
         - starch = board x 2 glue lines per fluting x 10 g/m2
         - ink    = 2 g per 0.861 m2 of blank (printed, no trim), wire = 1 g per 100 mm of height
         The trim and the slots are scrap; the finished carton (its Weight) has neither. The
         scrap is a by-product of each BoM, "Paper Trim Waste" in kg, sold to recyclers; its cost
         share is its resale value (__SCRAP_PRICE__ BDT/kg) as a % of the MO's material cost, so
         the carton is costed net of the scrap.

         Sale price per variant: a fixed price on the "Standard Group Price List" (variant prices
         multiply, attribute extra prices only add), about 1.5 x the material cost at the opening
         paper costs. Cost: FIFO, from what the MO actually consumes. -->

    <!-- Variant prices come from a pricelist: turn the Pricelists feature on (as the Settings
         checkbox does). A function, because base.group_user is noupdate: a record would only
         apply on install, not on upgrade. -->
    <function model="res.groups" name="write"
              eval="[[ref('base.group_user')], {'implied_ids': [Command.link(ref('product.group_product_pricelist'))]}]"/>

    <!-- The trim is a by-product of every BoM: turn the By-Products feature on (Manufacturing
         settings), as a function for the same reason. -->
    <function model="res.groups" name="write"
              eval="[[ref('base.group_user')], {'implied_ids': [Command.link(ref('mrp.group_mrp_byproducts'))]}]"/>

    <!-- Carton weights and volumes are small (0.191 kg, 0.0120 m3): 3 decimals on weight,
         4 on volume. A function, because these precisions are noupdate in Odoo. -->
    <function model="decimal.precision" name="write"
              eval="[[ref('product.decimal_stock_weight')], {'digits': 3}]"/>
    <function model="decimal.precision" name="write"
              eval="[[ref('product.decimal_volume')], {'digits': 4}]"/>

    <record id="pkg_categ_finished_goods" model="product.category">
        <field name="name">Finished Goods</field>
        <field name="property_cost_method">fifo</field>
        <field name="property_valuation">real_time</field>
    </record>

    <!-- The edge trim and the slots cut out of the board, baled and sold to paper recyclers by
         the kg. Produced by every carton MO (by-product), valued at its resale value. -->
    <record id="pkg_product_paper_trim_waste" model="product.template" context="{'default_uom_id': ref('uom.product_uom_kgm')}">
        <field name="name">Paper Trim Waste</field>
        <field name="default_code">__SCRAP_CODE__</field>
        <field name="categ_id" ref="pkg_categ_finished_goods"/>
        <field name="type">consu</field>
        <field name="is_storable" eval="True"/>
        <field name="sale_ok" eval="True"/>
        <field name="purchase_ok" eval="False"/>
        <field name="list_price">__SCRAP_PRICE__</field>
        <field name="description_sale">Corrugated board trim and slot waste, baled, for recycling</field>
        <field name="image_1920" type="bytes" file="standard_group_demo/static/img/carton/paper_trim_waste.png"/>
    </record>

    <record id="pkg_attribute_ply" model="product.attribute">
        <field name="name">Ply</field>
        <field name="create_variant">always</field>
        <field name="display_single_value" eval="True"/>
        <field name="sequence">40</field>
    </record>
''')
for ply in PLY_VALUES:
    w('''    <record id="pkg_attribute_ply_%d" model="product.attribute.value">
        <field name="name">%d Ply</field>
        <field name="attribute_id" ref="pkg_attribute_ply"/>
        <field name="sequence">%d</field>
    </record>
''' % (ply, ply, ply))
w('''
    <record id="pkg_attribute_carton_size" model="product.attribute">
        <field name="name">Size (L x W x H)</field>
        <field name="create_variant">always</field>
        <field name="display_single_value" eval="True"/>
        <field name="sequence">50</field>
    </record>
''')
for i, (key, L, W, H) in enumerate(SIZE_VALUES):
    w('''    <record id="pkg_attribute_carton_size_%s" model="product.attribute.value">
        <field name="name">%dx%dx%d mm</field>
        <field name="attribute_id" ref="pkg_attribute_carton_size"/>
        <field name="sequence">%d</field>
    </record>
''' % (key, L, W, H, (i + 1) * 10))
w('''
    <record id="pkg_attribute_paper_grade" model="product.attribute">
        <field name="name">Paper Grade</field>
        <field name="create_variant">always</field>
        <field name="display_single_value" eval="True"/>
        <field name="sequence">60</field>
    </record>
''')
for i, (gk, glabel, *_rest) in enumerate(GRADES):
    w('''    <record id="pkg_attribute_paper_grade_%s" model="product.attribute.value">
        <field name="name">%s</field>
        <field name="attribute_id" ref="pkg_attribute_paper_grade"/>
        <field name="sequence">%d</field>
    </record>
''' % (gk, glabel, (i + 1) * 10))

w('''
    <!-- Replenish on Order (MTO) is archived on a new database: unarchive it (with its
         rules, as Inventory > Configuration > Routes does) so the Carton Box can use it. -->
    <function model="stock.route" name="write"
              eval="[[ref('stock.route_warehouse0_mto')], {'active': True}]"/>

    <record id="pkg_product_carton" model="product.template" context="{'default_uom_id': ref('uom.product_uom_unit')}">
        <field name="name">Carton Box</field>
        <field name="categ_id" ref="pkg_categ_finished_goods"/>
        <field name="type">consu</field>
        <field name="is_storable" eval="True"/>
        <field name="sale_ok" eval="True"/>
        <field name="purchase_ok" eval="False"/>
        <!-- Made to order: a confirmed sales order creates the MO (the Manufacture route applies
             by itself, from the BoM). -->
        <field name="route_ids" eval="[Command.link(ref('stock.route_warehouse0_mto'))]"/>
        <!-- packed in bundles of 25: the Delivery Challan and Packing List count them -->
        <field name="uom_ids" eval="[Command.link(ref('pkg_uom_bundle_25'))]"/>
        <!-- fallback only: every variant has its own price on the Standard Group Price List -->
        <field name="list_price">%d</field>
        <field name="description_sale">Corrugated carton (RSC), kraft, 1-colour black print, stitched joint</field>
        <field name="image_1920" type="bytes" file="standard_group_demo/static/img/carton/carton_3p_s_std.png"/>
    </record>

    <!-- The values are linked, never set: the cartons the Estimation inserts (Insert into
         Product) add their size or grade to these lines, and an update keeps them (a set would
         take them off again and archive or delete those variants). -->
    <record id="pkg_carton_line_ply" model="product.template.attribute.line">
        <field name="product_tmpl_id" ref="pkg_product_carton"/>
        <field name="attribute_id" ref="pkg_attribute_ply"/>
        <field name="sequence">10</field>
        <field name="value_ids" eval="[%s]"/>
    </record>
    <record id="pkg_carton_line_size" model="product.template.attribute.line">
        <field name="product_tmpl_id" ref="pkg_product_carton"/>
        <field name="attribute_id" ref="pkg_attribute_carton_size"/>
        <field name="sequence">20</field>
        <field name="value_ids" eval="[%s]"/>
    </record>
    <record id="pkg_carton_line_grade" model="product.template.attribute.line">
        <field name="product_tmpl_id" ref="pkg_product_carton"/>
        <field name="attribute_id" ref="pkg_attribute_paper_grade"/>
        <field name="sequence">30</field>
        <field name="value_ids" eval="[%s]"/>
    </record>
''' % (min(v['price'] for v in variants),
       ', '.join("Command.link(ref('pkg_attribute_ply_%d'))" % p for p in PLIES),
       ', '.join("Command.link(ref('pkg_attribute_carton_size_%s'))" % s[0] for s in SIZES),
       ', '.join("Command.link(ref('pkg_attribute_paper_grade_%s'))" % g[0] for g in GRADES)))

w('''
    <!-- xml ids for the variants (pkg_carton_<ply>p_<size>_<grade>), used below. -->
    <function model="ir.model.data" name="_update_xmlids">
        <value model="base" eval="[''')
items = []
for v in variants:
    dom = ["('product_tmpl_id', '=', obj().env.ref('standard_group_demo.pkg_product_carton').id)"]
    for ref in ('pkg_attribute_ply_%d' % v['ply'], 'pkg_attribute_carton_size_%s' % v['size'], 'pkg_attribute_paper_grade_%s' % v['grade']):
        dom.append("('product_template_attribute_value_ids.product_attribute_value_id', '=', obj().env.ref('standard_group_demo.%s').id)" % ref)
    items.append('''{
            'xml_id': 'standard_group_demo.%s',
            'record': obj().env['product.product'].search([%s]),
            'noupdate': False,
        }''' % (v['id'], ', '.join(dom)))
w(', '.join(items))
w(''']"/>
    </function>
''')

w('''
    <!-- Per variant: internal reference, picture and logistics. Weight = the finished carton
         (board without the slots cut out, plus ink and wire); volume = L x W x H (inside) of the
         erected box. HS code: printed on the Proforma Invoice (bd_proforma_invoice); the carton
         specification is in the variant's attributes (Ply, Size, Paper Grade). -->
''')
for v in variants:
    w('''    <record id="%s" model="product.product">
        <field name="default_code">%s</field>
        <field name="image_variant_1920" type="bytes" file="standard_group_demo/static/img/carton/%s"/>
        <field name="weight">%.3f</field>
        <field name="volume">%.4f</field>
        <field name="hs_code">%s</field>
    </record>
''' % (v['id'], v['code'], v['img'], v['weight'], v['volume'], HS_CODE))

w('''
    <!-- Sale price per variant, in USD per carton: the cartons are sold as deemed export (local
         back-to-back LC, in USD). The BDT price at USD_RATE. noupdate: the opening prices only, a
         module update keeps the prices changed since (Action > Update Sales Price, sale_price_margin). -->
    <data noupdate="1">
    <record id="pkg_pricelist" model="product.pricelist">
        <field name="name">Standard Group Price List</field>
        <field name="currency_id" ref="base.USD"/>
        <field name="sequence">1</field>
    </record>
''')
for v in variants:
    w('''    <record id="pkg_pricelist_item_%s" model="product.pricelist.item">
        <field name="pricelist_id" ref="pkg_pricelist"/>
        <field name="applied_on">0_product_variant</field>
        <field name="product_tmpl_id" ref="pkg_product_carton"/>
        <field name="product_id" ref="%s"/>
        <field name="compute_price">fixed</field>
        <field name="fixed_price">%.2f</field>
    </record>
''' % (v['id'][len('pkg_'):], v['id'], v['price'] / USD_RATE))
w('''    </data>
''')

w('''
    <!-- One BoM per variant, for 100 cartons: its operations (minutes per 100 cartons) and
         materials, each consumed at its operation; the trim comes off the corrugator -->
''')
for v in variants:
    b = 'pkg_bom_' + v['id'][len('pkg_'):]
    p = v['per100']
    w('''    <!-- %s: %d Ply %dx%dx%d, liner %d / fluting %d GSM, %s reel %d-up, trim %.1f %%,
         board %.4f m2 per carton (blank %.4f), scrap %.3f kg (trim %.3f + slots %.3f), material %.2f BDT
         gross, %.2f net of the scrap (by-product cost share %.2f %%) -->
    <record id="%s" model="mrp.bom">
        <field name="product_tmpl_id" ref="pkg_product_carton"/>
        <field name="product_id" ref="%s"/>
        <field name="product_qty">100</field>
        <field name="uom_id" ref="uom.product_uom_unit"/>
        <field name="type">normal</field>
    </record>
''' % (v['code'], v['ply'], v['L'], v['W'], v['H'], v['lg'], v['fg'], v['deckle'], v['ups'], v['trim'] * 100,
       v['area'], v['blank'], v['trim_kg'] + v['slot_kg'], v['trim_kg'], v['slot_kg'], v['gross_cost'], v['cost'], v['cost_share'], b, v['id']))
    blank_len = (2 * (v['L'] + v['W']) + JOINT) / 1000  # m, along the reel
    ops = [  # key, name, work center, minutes per 100 cartons
        ('corrugating', 'Corrugating', 'pkg_workcenter_corrugator', 100 / v['ups'] * blank_len / CORRUGATOR_SPEED),
        ('printing', 'Printing &amp; Slotting', 'pkg_workcenter_printer_slotter', 100 / PRINTER_SPEED),
        ('stitching', 'Stitching', 'pkg_workcenter_stitcher', 100 / STITCH_SPEED),
        ('bundling', 'Bundling', 'pkg_workcenter_bundling', 100 / BUNDLE),
    ]
    for seq, (key, name, wc, minutes) in enumerate(ops, 1):
        w('''    <record id="%s_op_%s" model="mrp.routing.workcenter">
        <field name="bom_id" ref="%s"/>
        <field name="name">%s</field>
        <field name="workcenter_id" ref="%s"/>
        <field name="sequence">%d</field>
        <field name="time_mode">manual</field>
        <field name="time_cycle_manual">%.2f</field>
    </record>
''' % (b, key, b, name, wc, seq * 10, minutes))
    comps = [
        ('liner', 'ref="pkg_reel_liner_%d_%d"' % (v['lg'], v['deckle_x']), p['liner']),
        ('fluting', 'ref="pkg_reel_fluting_%d_%d"' % (v['fg'], v['deckle_x']), p['flute']),
        ('starch', "search=\"[('default_code', '=', 'RM-STARCH')]\"", p['starch']),
        ('ink', "search=\"[('default_code', '=', 'RM-INK-BLK')]\"", p['ink']),
        ('wire', "search=\"[('default_code', '=', 'RM-WIRE')]\"", p['wire']),
    ]
    # each material is consumed at its operation
    used_at = {'liner': 'corrugating', 'fluting': 'corrugating', 'starch': 'corrugating', 'ink': 'printing', 'wire': 'stitching'}
    for name, prod, qty in comps:
        w('''    <record id="%s_%s" model="mrp.bom.line">
        <field name="bom_id" ref="%s"/>
        <field name="product_id" %s/>
        <field name="product_qty">%.2f</field>
        <field name="uom_id" ref="uom.product_uom_kgm"/>
        <field name="operation_id" ref="%s_op_%s"/>
    </record>
''' % (b, name, b, prod, qty, b, used_at[name]))
    w('''    <record id="%s_trim_waste" model="mrp.bom.byproduct">
        <field name="bom_id" ref="%s"/>
        <field name="product_id" search="[('default_code', '=', '%s')]"/>
        <field name="product_qty">%.2f</field>
        <field name="uom_id" ref="uom.product_uom_kgm"/>
        <field name="cost_share">%.2f</field>
        <field name="operation_id" ref="%s_op_corrugating"/>
    </record>
''' % (b, b, SCRAP_CODE, v['scrap100'], v['cost_share'], b))
w('</odoo>\n')

with open(os.path.join(MOD, 'data/pkg_carton_data.xml'), 'w') as f:
    f.write(''.join(X).replace('__SCRAP_CODE__', SCRAP_CODE).replace('__SCRAP_PRICE__', '%.2f' % SCRAP_PRICE))

print('cutting plan, blank width (W + H) across the reel, min edge trim %d mm:' % MIN_EDGE_TRIM)
for key, L, W, H in SIZES:
    v = next(x for x in variants if x['size'] == key)
    print('  %dx%dx%d  blank %d x %d mm  ' % (L, W, H, 2 * (L + W) + JOINT, W + H) + '  '.join(
        '%s %d-up trim %d mm %.1f%%' % (dn, u, t, f * 100) for dn, (u, t, f) in v['cuts'].items()) + '  -> ' + v['deckle'])
for v in variants:
    print('%-24s %s board %.4f m2 blank %.4f  carton %.3f kg  scrap %.3f kg (trim %.3f + slots %.3f)' % (
        v['code'], v['deckle'], v['area'], v['blank'], v['weight'], v['trim_kg'] + v['slot_kg'], v['trim_kg'], v['slot_kg']))
for v in variants:
    p = v['per100']
    print('%-24s liner %6.2f flute %6.2f starch %5.2f | scrap %6.2f kg share %5.2f%% | cost %6.2f -> net %6.2f price %4d' % (
        v['code'], p['liner'], p['flute'], p['starch'], v['scrap100'], v['cost_share'], v['gross_cost'], v['cost'], v['price']))
