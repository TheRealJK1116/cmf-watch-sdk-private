"""Builds flux.bin, a take on Apple's Flux face for the CMF Watch Pro 2: hours over minutes in large numerals, and a
colour that climbs the screen with the seconds, turning the numerals dark where it has passed.

Run: python watchface/flux.py   (needs Pillow and lz4)

Above the edge: numerals in the colour on a faint wash of it. Below: the colour, numerals black. The colour is the one
chosen in the watch's face editor; every picture is only a shape (4-bit alpha) that the watch paints.

The format cannot move an edge, so there is a background picture for each ten seconds and, over it, one strip per
second. Strips of colour and slices of black numerals have visibility conditions on the seconds. All is cut to the
round screen."""

from PIL import Image, ImageDraw

from build import C, OUT, S, SS, build, canvas, image, shrink

SEC_TENS, SEC_ONES = 0x10, 0x11
HOUR_TENS, HOUR_ONES, MINUTE_TENS, MINUTE_ONES = 0x05, 0x06, 0x0C, 0x0D
EQ, GTE, LTE = 1, 5, 6
ACCENT_SLOT, ACCENT = 1, (255, 65, 8)  # the watch's colour 1, its own orange (fw/wp2-core/src/accent.rs)
WASH = 68  # how strong the colour is above the edge, of 255
BAND = 8  # one second: 59 strips of 8 px reach the top

# the numerals interlock: tall, short over short, tall; the right column is the wide one
TALL, SHORT, GAP = 200, 152, 10
NARROW, WIDE = 106, 158
LEFT, RIGHT, TOP = C - 138, C - 138 + NARROW + 12, C - 181
# source, x, y, width, height, how many numerals the source can show
PLACES = ((HOUR_TENS, LEFT, TOP, NARROW, TALL, 3), (HOUR_ONES, RIGHT, TOP, WIDE, SHORT, 10),
          (MINUTE_TENS, LEFT, TOP + TALL + GAP, NARROW, SHORT, 6), (MINUTE_ONES, RIGHT, TOP + SHORT + GAP, WIDE, TALL, 10))
THICK, R = 34, 40


def path(points):
    """A polyline with rounded corners, as dense points."""
    out = [points[0]]
    for before, corner, after in zip(points, points[1:], points[2:]):
        def toward(end):
            dx, dy = end[0] - corner[0], end[1] - corner[1]
            length = (dx * dx + dy * dy) ** 0.5
            r = min(R - THICK / 2 + 6, length / 2)
            return corner[0] + dx / length * r, corner[1] + dy / length * r

        a, b = toward(before), toward(after)
        for i in range(13):
            t = i / 12
            out.append(tuple((1 - t) ** 2 * a[k] + 2 * t * (1 - t) * corner[k] + t * t * b[k] for k in (0, 1)))
    out.append(points[-1])
    return out


def glyph(digit, w, h):
    """One numeral, filling a w x h box: its shape as an alpha mask."""
    img = canvas(w, h)
    d = ImageDraw.Draw(img)
    color = (255, 255, 255, 255)
    x0, x1, y0, y1, ym = THICK / 2, w - THICK / 2, THICK / 2, h - THICK / 2, h / 2

    def box(a, b, c, e, radius):
        radius = min(radius, (c - a) / 2, (e - b) / 2)
        d.rounded_rectangle((a * SS, b * SS, c * SS - 1, e * SS - 1), radius * SS, outline=color, width=THICK * SS)

    def line(*points):
        dense = [(x * SS, y * SS) for x, y in path(list(points))]
        d.line(dense, fill=color, width=THICK * SS)
        r = THICK * SS / 2
        for x, y in dense[1:-1]:  # round off the joins between the segments
            d.ellipse((x - r, y - r, x + r, y + r), fill=color)

    def bar(a, b, c, e):
        d.rectangle((a * SS, b * SS, c * SS - 1, e * SS - 1), fill=color)

    if digit == 0:
        box(0, 0, w, h, R)
    elif digit == 1:  # against the right edge, so it stands next to its neighbour
        stem = w - THICK / 2
        bar(w - THICK, 0, w, h)
        d.polygon([(x * SS, y * SS) for x, y in ((stem, 0), (0, 36), (0, 74), (stem, 39))], fill=color)
    elif digit == 2:
        line((0, y0), (x1, y0), (x1, ym), (x0, ym), (x0, y1), (w, y1))
    elif digit == 3:
        line((0, y0), (x1, y0), (x1, ym), (w * 0.22, ym))
        line((w * 0.22, ym), (x1, ym), (x1, y1), (0, y1))
    elif digit == 4:
        line((x0, 0), (x0, h * 0.66), (w, h * 0.66))
        bar(w - THICK, 0, w, h)
    elif digit == 5:
        line((w, y0), (x0, y0), (x0, ym), (x1, ym), (x1, y1), (0, y1))
    elif digit in (6, 9):
        line((w, y0), (x0, y0), (x0, y1), (x1, y1), (x1, ym), (x0, ym))
    elif digit == 7:
        line((0, y0), (x1, y0), (x1, h * 0.30), (w * 0.36, h))
    elif digit == 8:
        box(0, 0, w, ym + THICK / 2, R - 6)
        box(0, ym - THICK / 2, w, h, R - 6)
    img = shrink(img).getchannel("A")
    return img.rotate(180) if digit == 9 else img


def paint(node, color=None, level=None):
    """What the watch paints a shape with: the chosen colour, or (`color`) a fixed one."""
    m = node["meta"]
    how = bytes([*color, 1, 255]) if color else bytes([ACCENT_SLOT, 0, 0, 4, 0])
    return {**node, "meta": m[:4] + how + m[9:], "color": color}


def circle():
    img = Image.new("L", (S * SS, S * SS))
    ImageDraw.Draw(img).ellipse((0, 0, S * SS - 1, S * SS - 1), fill=255)
    return img.resize((S, S), Image.LANCZOS)


def screens():
    disc = circle()
    glyphs = [[glyph(d, w, h) for d in range(count)] for _, _, _, w, h, count in PLACES]
    slices = {}

    def numerals():
        return [image(glyphs[i], x, y, source) for i, (source, x, y, *_) in enumerate(PLACES)]

    def black_numerals(top, height):
        for i, (source, x, y, w, h, _) in enumerate(PLACES):
            a, b = max(top, y), min(top + height, y + h)
            if a < b:
                if (i, a - y, b - y) not in slices:
                    slices[i, a - y, b - y] = [g.crop((0, a - y, w, b - y)) for g in glyphs[i]]
                yield paint(image(slices[i, a - y, b - y], x, a, source), (0, 0, 0))

    def strip(top, height):
        """The part of the round screen in this row range, as a shape of its own."""
        a, b = max(top, 0), top + height
        part = disc.crop((0, a, S, b))
        left, _, right, _ = part.getbbox()
        left, right = left & ~1, right + 1 & ~1
        return paint(image(part.crop((left, 0, right, b - a)), left, a))

    def background(ten):
        """The round screen with the colour up to the last complete ten seconds and the wash above, as one shape."""
        edge = S - BAND * 10 * ten
        shape = disc.point(lambda v: v * WASH // 255)
        shape.paste(disc.crop((0, edge, S, S)), (0, edge))
        return shape

    def only(ten):
        return [(SEC_TENS, GTE, ten), (SEC_TENS, LTE, ten)]

    def band(top, height, conditions):
        main.extend({**node, "when": conditions} for node in black_numerals(top, height))

    # One still picture of the whole screen for each ten seconds, so little is painted twice. (Pictures picked by the
    # seconds, sixty of the whole screen, did not show on a real watch.)
    main = [{**paint(image(background(ten), 0, 0)), "when": only(ten)} for ten in range(6)]
    main += [paint(n) for n in numerals()]
    # Black numerals below the edge: for each complete ten, a block of 10 strips' height ...
    for ten in range(1, 6):
        band(S - 10 * BAND * ten, 10 * BAND, [(SEC_TENS, GTE, ten)])
    # ... and in the running ten, one strip of colour and numerals per second.
    for ten in range(6):
        for one in range(1, 10):
            top = S - BAND * (10 * ten + one)
            when = [*only(ten), (SEC_ONES, GTE, one)]
            main.append({**strip(top, BAND), "when": when})
            band(top, BAND, when)

    aod = [paint(n) for n in numerals()]
    return main, aod


def render(nodes, hour, minute, second, accent=ACCENT):
    """What the watch should show: for the preview pictures and the thumbnail."""
    values = {HOUR_TENS: hour // 10, HOUR_ONES: hour % 10, MINUTE_TENS: minute // 10, MINUTE_ONES: minute % 10,
              SEC_TENS: second // 10, SEC_ONES: second % 10}
    img = Image.new("RGB", (S, S))
    test = {EQ: lambda a, b: a == b, GTE: lambda a, b: a >= b, LTE: lambda a, b: a <= b}
    for node in nodes:
        if all(test[op](values[source], value) for source, op, value in node.get("when", [])):
            frames = node["frames"]
            mask = frames[values.get(node["meta"][9], 0) % len(frames)]
            img.paste(node["color"] or accent, (node["x"], node["y"]), mask)
    return img


def main():
    face, aod = screens()
    shot = render(face, 10, 9, 30)
    data = build("Flux", face, aod, shot.resize((270, 270), Image.LANCZOS).convert("RGBA"))
    (OUT / "flux.bin").write_bytes(data)
    shot.save(OUT / "flux-preview.png")
    sheet = Image.new("RGB", (4 * S + 30, S), (80, 80, 80))
    moments = ((10, 9, 0, ACCENT), (10, 9, 30, ACCENT), (2, 12, 37, (66, 77, 255)), (23, 58, 59, (13, 210, 90)))
    for i, (hour, minute, second, accent) in enumerate(moments):
        sheet.paste(render(face, hour, minute, second, accent), (i * (S + 10), 0))
    sheet.save(OUT / "flux-preview-seconds.png")
    print(f"flux.bin {len(data)} bytes, {len(face)} layers")


if __name__ == "__main__":
    main()
