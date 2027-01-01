"""Builds contour.bin, a stock watch face for the CMF Watch Pro 2: hours in solid condensed numerals, minutes in
three-line numerals laid over them, and the date.

Run: python watchface/contour.py <dir with roboto-latin-700-normal.woff>   (needs Pillow and lz4)
Date font: Roboto Bold (SIL OFL 1.1), npm @fontsource/roboto 5.2.8. The numerals are drawn here.

The screen is split: on the left the numerals are in the colour on black, on the right the date is black on the
colour. The colour is the one chosen in the watch's face editor (white to start).

Nothing is hidden or shown: every layer is always on screen and only picks a picture by a digit, the month or the
day."""

import math
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from build import C, OUT, S, SS, build, image, number, row

HOUR_TENS, HOUR_ONES, MINUTE_TENS, MINUTE_ONES, MONTH, DAY = 0x05, 0x06, 0x0C, 0x0D, 0x15, 0x17
THEME = 4  # the watch's colour number 4, white
WHITE, BLACK = (255, 255, 255), (0, 0, 0)

H = 220  # height of every numeral as drawn below, and the units of every number there
# The original runs its numerals off the glass. Here they are shrunk until the widest box, sharp corners and all, is
# inside the round screen.
K = 0.72
LEFT, TOP = 72, 80  # of the block the four numerals make


def even(v):
    return 2 * round(v / 2)


def placed(source, x, y, w):
    """A numeral's place on the screen from its place in the full-size drawing."""
    return source, round(LEFT + (x - 9) * K), round(TOP + (y - 20) * K), even(w * K)


# source, x, y, width in the full-size drawing
HOURS = ((HOUR_TENS, 9, 20, 138), (HOUR_ONES, 155, 20, 134))
MINUTES = ((MINUTE_TENS, 10, 224, 140), (MINUTE_ONES, 176, 224, 140))
HOUR_PLACES = tuple(placed(*p) for p in HOURS)
MINUTE_PLACES = tuple(placed(*p) for p in MINUTES)
HALO = round(10 * K)  # the gap of background colour around the minutes, where they cross the hours
SPLIT = 312  # left of it the numerals are in the colour on black, right of it the date is black on the colour
DATE_X, MONTH_Y, DAY_Y = 378, 204, 248
# The watch draws picture (month - 2) % 12: measured on a real one, where month % 12 read two months behind.
MONTHS = "FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC JAN".split()


# ---------------------------------------------------------------- strokes

def arc(cx, cy, r, start, end):
    """Points along a circle; degrees, 0 = right, 90 = down; end < start runs anticlockwise."""
    n = max(2, int(abs(end - start) / 4))
    return [(cx + r * math.cos(math.radians(start + (end - start) * i / n)),
             cy + r * math.sin(math.radians(start + (end - start) * i / n))) for i in range(n + 1)]


def offset(points, d):
    """The polyline moved `d` to its left, with mitred corners."""
    p = [points[0]]
    for q in points[1:]:
        if math.dist(q, p[-1]) > 0.01:
            p.append(q)
    closed = math.dist(p[0], p[-1]) < 0.01

    def normal(a, b):
        length = math.dist(a, b)
        return (b[1] - a[1]) / length, (a[0] - b[0]) / length

    normals = [normal(a, b) for a, b in zip(p, p[1:])]
    out = []
    for i, (x, y) in enumerate(p):
        a = normals[i - 1] if i else normals[-1] if closed else normals[0]
        b = normals[i] if i < len(normals) else normals[0] if closed else normals[-1]
        k = d / max(1 + a[0] * b[0] + a[1] * b[1], 0.15)
        out.append((x + (a[0] + b[0]) * k, y + (a[1] + b[1]) * k))
    return out


def stroke(draw, points, width):
    left, right = offset(points, width / 2), offset(points, -width / 2)
    for i in range(len(left) - 1):
        quad = (left[i], left[i + 1], right[i + 1], right[i])
        draw.polygon([(x * SS, y * SS) for x, y in quad], fill=255)


def drawn(w, strokes, width, turned):
    img = Image.new("L", (w * SS, H * SS))
    d = ImageDraw.Draw(img)
    for points in strokes:
        stroke(d, points, width)
    img = img.resize((even(w * K), round(H * K)), Image.LANCZOS)
    return img.rotate(180) if turned else img


# ---------------------------------------------------------------- the hours: solid, 48 px strokes

def solid(digit, w):
    s, cx = 24, w / 2
    r = cx - s
    bowl = min(r, 43)  # two bowls have to share the height
    top, bottom = s + bowl, H - s - bowl
    capsule = arc(cx, s + r, r, 180, 360) + arc(cx, H - s - r, r, 0, 180)
    six = arc(cx, top, bowl, 360, 180) + arc(cx, bottom, bowl, 180, -180)
    strokes = {
        0: [capsule + capsule[:1]],
        1: [[(w - 92, s - 1), (w, s - 1)], [(w - s, 0), (w - s, H)]],
        2: [arc(cx, top, bowl, 180, 378) + [(s, H - s), (w, H - s)]],
        3: [arc(cx, top, bowl, 180, 450) + [(22, top + bowl)],
            [(22, bottom - bowl)] + arc(cx, bottom, bowl, 270, 540)],
        4: [[(w - 34, -12), (s - 2, 154), (w, 154)], [(w - s - 6, 0), (w - s - 6, H)]],
        5: [[(w, s), (s, s), (s, bottom - bowl)] + arc(cx, bottom, bowl, 270, 540)],
        6: [six],
        7: [[(0, s), (w - 30, s), (38, H + 40)]],
        8: [arc(cx, top, bowl, 0, 360), arc(cx, bottom, bowl, 0, 360)],
        9: [six],
    }[digit]
    return drawn(w, strokes, 2 * s, digit == 9)


# ---------------------------------------------------------------- the minutes: three 11.5 px lines, 25.5 px apart

LINE, PITCH = 11.5, 25.5


def inline(digit):
    w, upper, lower = 140, 70, 150  # centres of the upper and lower curves
    cx = w / 2
    radius = [cx - LINE / 2 - PITCH * k for k in range(3)]
    edge = [LINE / 2 + PITCH * k for k in range(3)]
    waist = math.degrees(math.asin((lower - upper) / 2 / radius[0]))
    strokes = []
    for k in range(3):
        r, off = radius[k], edge[k]
        lean = 1.25 if k == 1 else 0  # the two middle lines of 3 and 8 meet as one
        if digit == 0:
            loop = arc(cx, upper, r, 180, 360) + arc(cx, lower, r, 0, 180)
            strokes.append(loop + loop[:1])
        elif digit == 1:
            x = w - edge[k]
            strokes.append([(20, off), (x, off), (x, H)])
        elif digit == 2:
            small = radius[2 - k]
            strokes.append(arc(cx, upper, r, 180, 450) + arc(cx, upper + r + small, small, 270, 180)
                           + [(cx - small, H - edge[2 - k]), (w, H - edge[2 - k])])
        elif digit == 3:
            if k == 0:
                strokes.append(arc(cx, upper, r, 180, 360 + waist) + arc(cx, lower, r, -waist, 180))
            else:
                strokes.append(arc(cx, upper + lean, r, 180, 450) + [(37, upper + lean + r)])
                strokes.append([(37, lower - lean - r)] + arc(cx, lower - lean, r, 270, 540))
        elif digit == 5:  # the outer line of the top is the inner one of the bowl
            small = radius[2 - k]
            strokes.append([(w, off), (off, off), (off, lower - small)] + arc(cx, lower, small, 270, 540))
        elif digit in (6, 9):
            if k == 0:
                strokes.append(arc(cx, upper, r, 360, 180) + arc(cx, lower, r, 180, -180))
            else:  # the inner lines of the top end on the outer line of the bowl; the bowl has its own rings
                join = lower - math.sqrt(radius[0] ** 2 - r ** 2)
                strokes += [arc(cx, upper, r, 360, 180) + [(cx - r, join)], arc(cx, lower, r, 0, 360)]
        elif digit == 8:
            if k == 0:
                loop = arc(cx, upper, r, 180 - waist, 360 + waist) + arc(cx, lower, r, -waist, 180 + waist)
                strokes.append(loop + loop[:1])
            else:
                strokes += [arc(cx, upper + lean, r, 0, 360), arc(cx, lower - lean, r, 0, 360)]
    if digit == 4:
        a, b, c = w - edge[2] - 0, w - edge[1], w - edge[0]
        strokes = [[(a, 0), (0, 186), (a, 186)], [(a, 62), (40, 161), (a, 161)], [(62, 136), (a, 136)],
                   [(a, 0), (a, H)], [(b, 0), (b, H)], [(c, 0), (c, H)]]
    elif digit == 7:
        middle = [(0, edge[1]), (98, edge[1]), (24, H + 40)]
        strokes = [offset(middle, d) for d in (-PITCH, 0, PITCH)]
    return drawn(w, strokes, LINE, digit == 9)


def halo(shape):
    """The numeral's outline filled in row by row and grown: what it clears of the hour behind it."""
    full = Image.new("L", (shape.width + 2 * HALO, shape.height + 2 * HALO))
    d = ImageDraw.Draw(full)
    solid_rows = shape.point(lambda v: 255 if v > 127 else 0)
    for y in range(shape.height):
        box = solid_rows.crop((0, y, shape.width, y + 1)).getbbox()
        if box:
            d.line((box[0] + HALO, y + HALO, box[2] - 1 + HALO, y + HALO), fill=255)
    return full.filter(ImageFilter.MaxFilter(2 * HALO + 1)).filter(ImageFilter.GaussianBlur(0.6))


# ---------------------------------------------------------------- the face

def paint(node, color=None):
    """What the watch paints a shape with: the chosen colour, or (`color`) a fixed one."""
    m = node["meta"]
    how = bytes([*color, 1, 255]) if color else bytes([THEME, 0, 0, 4, 0])
    return {**node, "meta": m[:4] + how + m[9:], "color": color}


def lettering(fonts, cap, strings):
    """Black words with real edges, each in a box as tall as its capitals."""
    size = cap
    while True:
        f = ImageFont.truetype(str(Path(fonts) / "roboto-latin-700-normal.woff"), size * SS)
        if -f.getbbox("H", anchor="ls")[1] >= cap * SS:
            break
        size += 1
    out = []
    for s in strings:
        w = math.ceil(f.getlength(s) / SS) + 2
        img = Image.new("RGBA", (w * SS, (cap + 4) * SS))
        ImageDraw.Draw(img).text((SS, (cap + 2) * SS), s, font=f, fill=BLACK + (255,), anchor="ls")
        out.append(img.resize((w, cap + 4), Image.LANCZOS))
    return out


def screens(fonts):
    disc = Image.new("L", (S * SS, S * SS))
    ImageDraw.Draw(disc).ellipse((0, 0, S * SS - 1, S * SS - 1), fill=255)
    disc = disc.resize((S, S), Image.LANCZOS)
    hours = [[solid(d, w) for d in range(3 if source == HOUR_TENS else 10)] for source, _, _, w in HOURS]
    lines = [inline(d) for d in range(10)]

    def on_disc(shape, x, y):
        """The part of a shape on the round screen: nothing may stick out, on the face selection screen either."""
        return ImageChops.multiply(shape, disc.crop((x, y, x + shape.width, y + shape.height)))

    halos = {source: [on_disc(halo(g), x - HALO, y - HALO) for g in lines] for source, x, y, _ in MINUTE_PLACES}
    minute_digits = lambda shapes, source: shapes[:6] if source == MINUTE_TENS else shapes

    def place(color):
        return [paint(image(hours[i], x, y, source), color) for i, (source, x, y, _) in enumerate(HOUR_PLACES)]

    def minutes(shapes, grow, color):
        return [paint(image(minute_digits(shapes[source] if grow else shapes, source), x - grow, y - grow, source),
                      color)
                for source, x, y, _ in MINUTE_PLACES]

    months = lettering(fonts, 23, MONTHS)
    width = max(m.width for m in months)
    cells = []
    for m in months:  # one width, so the picker stays centred
        cell = Image.new("RGBA", (width, m.height))
        cell.paste(m, ((width - m.width) // 2, 0))
        cells.append(cell)
    days = lettering(fonts, 39, "0123456789")
    date = [{**image(cells, DATE_X - width // 2, MONTH_Y - 14, MONTH), "color": None},
            row(DATE_X - 50, DAY_Y - days[0].height // 2, 100, days[0].height, [number(days, 2, 0, 0, DAY, auto=True)])]

    # the order is the stacking: hours, the gaps around the minutes, the minutes
    numerals = [*place(None), *minutes(halos, HALO, BLACK), *minutes(lines, 0, None)]
    panel = paint(image(disc.crop((SPLIT, 0, S, S)), SPLIT, 0))
    return [panel, *numerals, *date], numerals  # always on: the numerals alone


def render(nodes, hour, minute, month, day, theme=WHITE):
    """What the watch should show: for the preview pictures and the thumbnail."""
    values = {HOUR_TENS: hour // 10, HOUR_ONES: hour % 10, MINUTE_TENS: minute // 10, MINUTE_ONES: minute % 10,
              MONTH: month, DAY: day}
    img = Image.new("RGB", (S, S))
    for node in nodes:
        if node["tag"] == 0x68:
            x, y, w, _ = node["frame"]
            child = node["children"][0]
            glyphs = [child["frames"][int(c)] for c in str(values[child["meta"][9]])]
            x += (w - sum(g.width for g in glyphs)) // 2
            for g in glyphs:
                img.paste(g, (x, y), g)
                x += g.width
            continue
        source = node["meta"][9]
        picture = node["frames"][(values.get(source, 0) - (2 if source == MONTH else 0)) % len(node["frames"])]
        if picture.mode == "L":
            img.paste(node["color"] or theme, (node["x"], node["y"]), picture)
        else:
            img.paste(picture, (node["x"], node["y"]), picture)
    return img


def main():
    face, aod = screens(sys.argv[1])
    shot = render(face, 1, 43, 12, 23)
    data = build("Contour", face, aod, shot.resize((270, 270), Image.LANCZOS).convert("RGBA"))
    (OUT / "contour.bin").write_bytes(data)
    shot.save(OUT / "contour-preview.png")
    moments = ((1, 43, 12, 23, WHITE), (10, 8, 1, 5, WHITE), (23, 56, 9, 30, (255, 190, 0)), (7, 29, 5, 17, (13, 210, 120)))
    sheet = Image.new("RGB", (4 * S + 30, S), (80, 80, 80))
    for i, (*when, theme) in enumerate(moments):
        sheet.paste(render(face, *when, theme), (i * (S + 10), 0))
    sheet.save(OUT / "contour-preview-times.png")
    render(aod, 1, 43, 12, 23).save(OUT / "contour-preview-aod.png")
    digits = Image.new("RGB", (10 * 115, 2 * 175), WHITE)
    for d in range(10):
        digits.paste(BLACK, (d * 115 + 5, 5), solid(d, 134))
        digits.paste(BLACK, (d * 115 + 5, 180), inline(d))
    digits.save(OUT / "contour-digits.png")
    print(f"contour.bin {len(data)} bytes, {len(face)} layers")


if __name__ == "__main__":
    main()
