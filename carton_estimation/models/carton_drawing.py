"""The carton drawn to scale from its size: the box (isometric) and its blank (die-line). One set of
shapes, drawn as SVG (the Estimation) or PNG (the variant's image: an SVG attachment is served as
text to non-admin users). Kept as plain functions, like carton_formula."""
import base64
import io
import math

from markupsafe import Markup, escape

from .carton_formula import JOINT

KRAFT_TOP = '#e2c08d'
KRAFT_LEFT = '#c99a5b'
KRAFT_RIGHT = '#b5854a'
EDGE = '#7a5a2e'
DIM = '#3b6ea8'
COS30 = math.cos(math.radians(30))
SIN30 = 0.5
VIEW_W = 300.0


# shapes: ('poly', points, fill, stroke_width, dash) / ('line', p, q, width, dash) /
#         ('text', x, y, label, size, color, rotate): x, y the middle of the baseline


def box_shapes(length, width, height):
    """The closed carton, isometric: L along the left face, W along the right one, H up"""
    view_h, pad = 230.0, 34.0
    span_x = (length + width) * COS30
    span_y = (length + width) * SIN30 + height
    scale = min((VIEW_W - 2 * pad) / span_x, (view_h - 2 * pad) / span_y)

    left = (VIEW_W - span_x * scale) / 2  # centred

    def iso(x, y, z):
        return (left + (x - y + width) * COS30 * scale, pad + ((x + y) * SIN30 - z + height) * scale)

    L, W, H = length, width, height
    shapes = [
        ('poly', [iso(0, W, 0), iso(L, W, 0), iso(L, W, H), iso(0, W, H)], KRAFT_LEFT, 1.2, None),
        ('poly', [iso(L, 0, 0), iso(L, W, 0), iso(L, W, H), iso(L, 0, H)], KRAFT_RIGHT, 1.2, None),
        ('poly', [iso(0, 0, H), iso(L, 0, H), iso(L, W, H), iso(0, W, H)], KRAFT_TOP, 1.2, None),
        # the outer flaps meet along the length, in the middle of the top
        ('line', iso(0, W / 2, H), iso(L, W / 2, H), 1.4, None),
    ]
    off = 14
    for a, b, label, side in ((iso(0, W, 0), iso(L, W, 0), 'L %d' % L, -1),
                              (iso(L, W, 0), iso(L, 0, 0), 'W %d' % W, 1)):
        angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        shapes.append(('text', (a[0] + b[0]) / 2 + side * off * 0.6, (a[1] + b[1]) / 2 + off + 4, label, 12, DIM,
                       angle))
    a, b = iso(0, W, 0), iso(0, W, H)
    shapes.append(('text', a[0] - 10, (a[1] + b[1]) / 2, 'H %d' % H, 12, DIM, -90))
    return shapes, view_h


def blank_shapes(length, width, height):
    """The blank, flat: joint + L + W + L + W across, flap / H / flap down; creases dashed, slots cut"""
    blank_length = 2 * (length + width) + JOINT
    flap = width / 2
    blank_width = 2 * flap + height
    pad_t, pad_b, pad_side = 22.0, 10.0, 10.0
    scale = min((VIEW_W - 2 * pad_side) / blank_length, 200.0 / blank_width)  # a tall blank: 200 high
    view_h = pad_t + pad_b + blank_width * scale
    pad_l = (VIEW_W - blank_length * scale) / 2  # centred

    def pt(x, y):
        return (pad_l + x * scale, pad_t + y * scale)

    xs = [0]
    for p in (JOINT, length, width, length, width):
        xs.append(xs[-1] + p)
    shapes = [('poly', [pt(0, flap + JOINT * 0.3), pt(JOINT, flap), pt(JOINT, flap + height),
                        pt(0, flap + height - JOINT * 0.3)], KRAFT_LEFT, 1.2, None)]
    gap = 1.5 / scale  # the slots, drawn wider than 8 mm to be seen
    for i in range(1, 5):
        x0 = xs[i] + (gap if i > 1 else 0)
        x1 = xs[i + 1] - (gap if i < 4 else 0)
        shapes += [
            ('poly', [pt(x0, 0), pt(x1, 0), pt(x1, flap), pt(x0, flap)], KRAFT_TOP, 1.2, None),
            ('poly', [pt(xs[i], flap), pt(xs[i + 1], flap), pt(xs[i + 1], flap + height), pt(xs[i], flap + height)],
             KRAFT_LEFT, 1.2, None),
            ('poly', [pt(x0, flap + height), pt(x1, flap + height), pt(x1, blank_width), pt(x0, blank_width)],
             KRAFT_TOP, 1.2, None),
        ]
    # creases: across at the flaps, down between the panels
    shapes.append(('line', pt(JOINT, flap), pt(blank_length, flap), 1.0, (4, 3)))
    shapes.append(('line', pt(JOINT, flap + height), pt(blank_length, flap + height), 1.0, (4, 3)))
    for x in xs[1:-1]:
        shapes.append(('line', pt(x, flap), pt(x, flap + height), 1.0, (4, 3)))
    for i, name in ((1, 'L'), (2, 'W'), (3, 'L'), (4, 'W')):
        cx, cy = pt((xs[i] + xs[i + 1]) / 2, flap + height / 2)
        shapes.append(('text', cx, cy + 4, name, 11, EDGE, None))
    shapes.append(('text', VIEW_W / 2, 14, 'Blank %d x %d mm' % (blank_length, blank_width), 12, DIM, None))
    return shapes, view_h


# SVG

def _f(x):
    return '%.1f' % x


def _svg_shape(shape):
    kind = shape[0]
    if kind == 'poly':
        _k, points, fill, width, dash = shape
        return '<polygon points="%s" fill="%s" stroke="%s" stroke-width="%s" stroke-linejoin="round"%s/>' % (
            ' '.join('%s,%s' % (_f(x), _f(y)) for x, y in points), fill, EDGE, width,
            ' stroke-dasharray="%s %s"' % dash if dash else '')
    if kind == 'line':
        _k, p, q, width, dash = shape
        return '<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="%s"%s/>' % (
            _f(p[0]), _f(p[1]), _f(q[0]), _f(q[1]), EDGE, width, ' stroke-dasharray="%s %s"' % dash if dash else '')
    _k, x, y, label, size, color, rotate = shape
    transform = ' transform="rotate(%s %s %s)"' % (_f(rotate), _f(x), _f(y)) if rotate is not None else ''
    return ('<text x="%s" y="%s" text-anchor="middle" font-size="%s" font-weight="600" fill="%s" '
            'font-family="sans-serif"%s>%s</text>') % (_f(x), _f(y), size, color, transform, escape(label))


def _svg(shapes, view_h):
    return ('<svg viewBox="0 0 %d %s" width="100%%" style="max-width:%dpx" '
            'xmlns="http://www.w3.org/2000/svg">%s</svg>') % (
        VIEW_W, _f(view_h), VIEW_W, ''.join(_svg_shape(s) for s in shapes))


def drawing_html(length, width, height, caption=''):
    if not (length > 0 and width > 0 and height > 0):
        return False
    return Markup(
        '<div class="o_carton_drawing text-center">%s<div class="mt-2">%s</div>'
        '<div class="text-muted small mt-1">%s</div></div>'
    ) % (Markup(_svg(*box_shapes(length, width, height))), Markup(_svg(*blank_shapes(length, width, height))),
         caption)


# PNG

def _font(size):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1: one size only
        return ImageFont.load_default()


def _dashed(draw, p, q, width, dash, k):
    length = math.dist(p, q)
    if not length:
        return
    on, off = dash[0] * k, dash[1] * k
    ux, uy = (q[0] - p[0]) / length, (q[1] - p[1]) / length
    t = 0.0
    while t < length:
        e = min(t + on, length)
        draw.line([(p[0] + ux * t, p[1] + uy * t), (p[0] + ux * e, p[1] + uy * e)], fill=EDGE, width=width)
        t = e + off


def _png_shapes(image, shapes, k, dy):
    from PIL import Image, ImageDraw
    draw = ImageDraw.Draw(image)

    def at(p):
        return (p[0] * k, (p[1] + dy) * k)

    for shape in shapes:
        kind = shape[0]
        if kind == 'poly':
            _kind, points, fill, width, _dash = shape
            draw.polygon([at(p) for p in points], fill=fill, outline=EDGE, width=max(1, round(width * k)))
        elif kind == 'line':
            _kind, p, q, width, dash = shape
            if dash:
                _dashed(draw, at(p), at(q), max(1, round(width * k)), dash, k)
            else:
                draw.line([at(p), at(q)], fill=EDGE, width=max(1, round(width * k)))
        else:
            _kind, x, y, label, size, color, rotate = shape
            font = _font(round(size * k))
            x, y = at((x, y))
            if rotate is None:
                draw.text((x, y), label, fill=color, font=font, anchor='ms')
                continue
            # rotated about the middle of its baseline, as in the SVG
            left, top, right, bottom = draw.textbbox((0, 0), label, font=font, anchor='ms')
            half = int(max(right - left, bottom - top)) + 4
            layer = Image.new('RGBA', (2 * half, 2 * half), (0, 0, 0, 0))
            ImageDraw.Draw(layer).text((half, half), label, fill=color, font=font, anchor='ms')
            layer = layer.rotate(-rotate, center=(half, half), resample=Image.BICUBIC)
            image.paste(layer, (int(x - half), int(y - half)), layer)


def drawing_png(length, width, height, size=1024):
    """The box above its blank, on white, `size` px wide: base64 text (an Odoo image field's value)"""
    from PIL import Image
    if not (length > 0 and width > 0 and height > 0):
        return False
    box, box_h = box_shapes(length, width, height)
    blank, blank_h = blank_shapes(length, width, height)
    k = size / VIEW_W
    gap = 10.0
    image = Image.new('RGB', (size, int((box_h + gap + blank_h) * k)), 'white')
    _png_shapes(image, box, k, 0)
    _png_shapes(image, blank, k, box_h + gap)
    out = io.BytesIO()
    image.save(out, format='PNG', optimize=True)
    return base64.b64encode(out.getvalue()).decode()
