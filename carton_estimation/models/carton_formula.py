"""How much board, paper, starch, ink and wire a regular slotted carton (RSC) takes.

The same formula as tools/gen_cartons.py, which generated the demo cartons' BoMs: keep both alike.
All quantities are per 100 cartons (the BoM quantity), rounded to 2 decimals as in the BoMs.
"""

TAKE_UP = 1.45           # fluting paper per m2 of board (the waves)
STARCH_KG_M2 = 0.010     # starch per m2 of board and per glue line (2 lines per fluting)
JOINT = 35               # mm, the glue/stitch tab of the blank
SLOT_WIDTH = 8           # mm, the 6 slots between the flaps
MIN_EDGE_TRIM = 30       # mm, both edges together: the least the corrugator trims off a reel
INK_KG_M2 = 0.002 / 0.861  # flexo ink per m2 of printed blank
WIRE_KG_PER_MM = 0.001 / 100  # stitching wire per mm of carton height


def r2(x):
    return round(x + 1e-9, 2)


def plies(ply):
    """(liners, flutings) of a board: 3 ply = 2 + 1, 5 ply = 3 + 2, 7 ply = 4 + 3"""
    return (ply + 1) // 2, (ply - 1) // 2


def deckle_options(blank_width, deckles):
    """The reel widths a blank fits in, the least edge trim (so the least scrap) first:
    [(deckle, ups, trim mm, trim fraction)]

    :param deckles: [(deckle, width mm)], the reel widths in stock
    """
    options = []
    for deckle, width in deckles:
        ups = (width - MIN_EDGE_TRIM) // blank_width
        if ups < 1:
            continue
        trim = width - ups * blank_width
        options.append((deckle, ups, trim, trim / width))
    return sorted(options, key=lambda o: o[3])


def compute(length, width, height, ply, liner_gsm, fluting_gsm, deckles, deckle=None):
    """The carton's blank, board and materials, cut from the reel width `deckle` (default: the one
    with the least trim). Raises ValueError when no reel is wide enough."""
    n_liner, n_flute = plies(ply)
    blank_length = 2 * (length + width) + JOINT
    blank_width = width + height  # flap + height + flap: runs across the reel (flutes vertical)
    options = deckle_options(blank_width, deckles)
    if not options:
        raise ValueError(blank_width)
    cut = next((o for o in options if o[0] == deckle), options[0])
    deckle, ups, trim_mm, trim = cut
    blank = blank_length * blank_width / 1e6           # m2 per carton
    area = blank / (1 - trim)                          # m2 of board run per carton, trim included
    per100 = {
        'liner': r2(100 * area * n_liner * liner_gsm / 1000),
        'fluting': r2(100 * area * n_flute * fluting_gsm / 1000 * TAKE_UP),
        'starch': r2(100 * area * n_flute * 2 * STARCH_KG_M2),
        'ink': r2(100 * INK_KG_M2 * blank),            # printed: no trim
        'wire': r2(100 * WIRE_KG_PER_MM * height),
    }
    board_gsm = n_liner * liner_gsm + n_flute * fluting_gsm * TAKE_UP + n_flute * 2 * STARCH_KG_M2 * 1000
    slot_waste = (6 * SLOT_WIDTH * width / 2 + 2 * JOINT * width / 2) / 1e6  # m2 cut out at the slotter
    weight = (blank - slot_waste) * board_gsm / 1000 + per100['ink'] / 100 + per100['wire'] / 100
    trim_kg = (area - blank) * board_gsm / 1000
    slot_kg = slot_waste * board_gsm / 1000
    return {
        'n_liner': n_liner,
        'n_flute': n_flute,
        'blank_length': blank_length,
        'blank_width': blank_width,
        'deckle': deckle,
        'ups': ups,
        'trim_mm': trim_mm,
        'trim': trim,
        'blank': blank,
        'slot_waste': slot_waste,
        'area': area,
        'board_gsm': board_gsm,
        'weight': weight,
        'per100': per100,
        'scrap100': r2(100 * (trim_kg + slot_kg)),
        'volume': length * width * height / 1e9,
    }


def deckle_width(name):
    """The width in mm of a reel width value such as 54" (inches) or 1372 mm"""
    import re
    match = re.search(r'(\d+(?:\.\d+)?)', name or '')
    if not match:
        return 0
    value = float(match.group(1))
    return int(round(value * 25.4)) if ('"' in name or 'in' in name.lower()) else int(value)
