"""The carton drawn to scale from its size: the box (isometric) and its blank (die-line), as SVG.
Kept as plain functions, like carton_formula."""
import math

from markupsafe import Markup, escape

from .carton_formula import JOINT

KRAFT_TOP = '#e2c08d'
KRAFT_LEFT = '#c99a5b'
KRAFT_RIGHT = '#b5854a'
EDGE = '#7a5a2e'
CREASE = '#7a5a2e'
DIM = '#3b6ea8'
COS30 = math.cos(math.radians(30))
SIN30 = 0.5


def _fmt(x):
    return '%.1f' % x


def _poly(points, fill, stroke=EDGE, width=1.2, dash=None):
    return '<polygon points="%s" fill="%s" stroke="%s" stroke-width="%s" stroke-linejoin="round"%s/>' % (
        ' '.join('%s,%s' % (_fmt(x), _fmt(y)) for x, y in points), fill, stroke, width,
        ' stroke-dasharray="%s"' % dash if dash else '')


def _line(p, q, color=EDGE, width=1.0, dash=None):
    return '<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" stroke-width="%s"%s/>' % (
        _fmt(p[0]), _fmt(p[1]), _fmt(q[0]), _fmt(q[1]), color, width,
        ' stroke-dasharray="%s"' % dash if dash else '')


def _text(x, y, label, anchor='middle', size=12, color=DIM, weight='600', rotate=None):
    transform = ' transform="rotate(%s %s %s)"' % (rotate, _fmt(x), _fmt(y)) if rotate is not None else ''
    return ('<text x="%s" y="%s" text-anchor="%s" font-size="%s" font-weight="%s" fill="%s" '
            'font-family="sans-serif"%s>%s</text>') % (_fmt(x), _fmt(y), anchor, size, weight, color, transform,
                                                     escape(label))


def box_svg(length, width, height):
    """The closed carton, isometric: L along the left face, W along the right one, H up"""
    view_w, view_h, pad = 300.0, 230.0, 34.0
    span_x = (length + width) * COS30
    span_y = (length + width) * SIN30 + height
    scale = min((view_w - 2 * pad) / span_x, (view_h - 2 * pad) / span_y)

    def iso(x, y, z):
        return (pad + (x - y + width) * COS30 * scale, pad + ((x + y) * SIN30 - z + height) * scale)

    L, W, H = length, width, height
    top = [iso(0, 0, H), iso(L, 0, H), iso(L, W, H), iso(0, W, H)]
    left = [iso(0, W, 0), iso(L, W, 0), iso(L, W, H), iso(0, W, H)]
    right = [iso(L, 0, 0), iso(L, W, 0), iso(L, W, H), iso(L, 0, H)]
    parts = [_poly(left, KRAFT_LEFT), _poly(right, KRAFT_RIGHT), _poly(top, KRAFT_TOP),
             # the outer flaps meet along the length, in the middle of the top
             _line(iso(0, W / 2, H), iso(L, W / 2, H), EDGE, 1.4)]
    # dimension labels, outside the edges
    off = 14
    a, b = iso(0, W, 0), iso(L, W, 0)
    parts.append(_text((a[0] + b[0]) / 2 - off * 0.6, (a[1] + b[1]) / 2 + off + 4, 'L %d' % L,
                       rotate=_fmt(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))))
    a, b = iso(L, W, 0), iso(L, 0, 0)
    parts.append(_text((a[0] + b[0]) / 2 + off * 0.6, (a[1] + b[1]) / 2 + off + 4, 'W %d' % W,
                       rotate=_fmt(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))))
    a, b = iso(0, W, 0), iso(0, W, H)
    parts.append(_text(a[0] - 10, (a[1] + b[1]) / 2, 'H %d' % H, rotate=-90))
    return '<svg viewBox="0 0 %d %d" width="100%%" style="max-width:%dpx" xmlns="http://www.w3.org/2000/svg">%s</svg>' % (
        view_w, view_h, view_w, ''.join(parts))


def blank_svg(length, width, height):
    """The blank, flat: joint + L + W + L + W across, flap / H / flap down; creases dashed, slots cut"""
    blank_length = 2 * (length + width) + JOINT
    flap = width / 2
    blank_width = 2 * flap + height
    view_w, pad_l, pad_t, pad_r, pad_b = 300.0, 10.0, 22.0, 10.0, 10.0
    scale = min((view_w - pad_l - pad_r) / blank_length, 200.0 / blank_width)  # a tall blank: 200 px high
    view_h = pad_t + pad_b + blank_width * scale
    pad_l = (view_w - blank_length * scale) / 2  # centred

    def pt(x, y):
        return (pad_l + x * scale, pad_t + y * scale)

    panels = [JOINT, length, width, length, width]
    xs = [0]
    for p in panels:
        xs.append(xs[-1] + p)
    parts = []
    # the body (height) all along, the flaps on the four panels (not the joint)
    parts.append(_poly([pt(0, flap + JOINT * 0.3), pt(JOINT, flap), pt(JOINT, flap + height),
                        pt(0, flap + height - JOINT * 0.3)], KRAFT_LEFT))
    for i in range(1, 5):
        x0, x1 = xs[i], xs[i + 1]
        gap = 4  # the slot, drawn wider than 8 mm to be seen
        parts.append(_poly([pt(x0 + (gap if i > 1 else 0), 0), pt(x1 - (gap if i < 4 else 0), 0),
                            pt(x1 - (gap if i < 4 else 0), flap), pt(x0 + (gap if i > 1 else 0), flap)], KRAFT_TOP))
        parts.append(_poly([pt(x0, flap), pt(x1, flap), pt(x1, flap + height), pt(x0, flap + height)], KRAFT_LEFT))
        parts.append(_poly([pt(x0 + (gap if i > 1 else 0), flap + height), pt(x1 - (gap if i < 4 else 0), flap + height),
                            pt(x1 - (gap if i < 4 else 0), blank_width), pt(x0 + (gap if i > 1 else 0), blank_width)],
                           KRAFT_TOP))
    # creases: across at the flaps, down between the panels
    parts.append(_line(pt(JOINT, flap), pt(blank_length, flap), CREASE, 1, '4 3'))
    parts.append(_line(pt(JOINT, flap + height), pt(blank_length, flap + height), CREASE, 1, '4 3'))
    for x in xs[1:-1]:
        parts.append(_line(pt(x, flap), pt(x, flap + height), CREASE, 1, '4 3'))
    # panel names and the overall size
    for i, name in ((1, 'L'), (2, 'W'), (3, 'L'), (4, 'W')):
        cx, cy = pt((xs[i] + xs[i + 1]) / 2, flap + height / 2)
        parts.append(_text(cx, cy + 4, name, size=11, color=EDGE))
    parts.append(_text(view_w / 2, 14, 'Blank %d x %d mm' % (blank_length, blank_width), size=12))
    return '<svg viewBox="0 0 %d %s" width="100%%" style="max-width:%dpx" xmlns="http://www.w3.org/2000/svg">%s</svg>' % (
        view_w, _fmt(view_h), view_w, ''.join(parts))


def drawing_html(length, width, height, caption=''):
    if not (length > 0 and width > 0 and height > 0):
        return False
    return Markup(
        '<div class="o_carton_drawing text-center">%s<div class="mt-2">%s</div>'
        '<div class="text-muted small mt-1">%s</div></div>'
    ) % (Markup(box_svg(length, width, height)), Markup(blank_svg(length, width, height)), caption)
