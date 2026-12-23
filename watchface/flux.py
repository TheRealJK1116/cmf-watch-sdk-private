"""Builds flux.bin, a take on Apple's Flux face for the CMF Watch Pro 2: hours over minutes in large numerals, and a
colour that climbs the screen with the seconds, turning the numerals dark where it has passed.

Run: python watchface/flux.py   (needs Pillow and lz4)

The watch's format cannot move an edge, so the colour is BANDS horizontal strips, each with a visibility condition on
the seconds, and each strip carries its own slice of the dark numerals. The colour is the one chosen in the watch's
face editor; it starts as the watch's grey, as in the original."""

from PIL import Image, ImageDraw

from build import C, OUT, S, SS, build, canvas, image, number, row, shrink

SEC_TENS, SEC_ONES, HOUR, MINUTE = 0x10, 0x11, 0x01, 0x0B
EQ, GTE, LTE = 1, 5, 6
FILL = (90, 89, 90)  # the watch's colour 3, grey (0x5ACB, fw/wp2-core/src/accent.rs)
FILL_SLOT = 3
STEP = 2  # seconds per band
BANDS, BAND = 60 // STEP, 16  # 30 strips of 16 px

# numerals: a W x H cell, THICK strokes, corners of radius R; CELL adds the space between the two columns
W, H, THICK, R = 132, 170, 33, 40
CELL = W + 16
TOPS = (52, 244)  # hour row, minute row; 192 = 12 bands apart, so both rows cut into the same slices
LEFT = C - CELL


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


def glyph(digit, color):
    """One numeral, centred in its cell."""
    img = canvas(W, H)
    d = ImageDraw.Draw(img)
    x0, x1, y0, y1, ym = THICK / 2, W - THICK / 2, THICK / 2, H - THICK / 2, H / 2

    def box(a, b, c, e, radius):
        d.rounded_rectangle((a * SS, b * SS, c * SS - 1, e * SS - 1), radius * SS, outline=color, width=THICK * SS)

    def line(*points):
        dense = [(x * SS, y * SS) for x, y in path(list(points))]
        d.line(dense, fill=color, width=THICK * SS)
        r = THICK * SS / 2
        for x, y in dense[1:-1]:  # round off the joins between the segments
            d.ellipse((x - r, y - r, x + r, y + r), fill=color)

    # open ends run to the cell's edge
    left, right = 0, W
    if digit == 0:
        box(0, 0, W, H, R)
    elif digit == 1:
        stem = W * 0.70
        d.rectangle(((stem - THICK / 2) * SS, 0, (stem + THICK / 2) * SS, H * SS), fill=color)
        d.polygon([(x * SS, y * SS) for x, y in ((stem, 0), (W * 0.06, 34), (W * 0.06, 70), (stem, 37))], fill=color)
    elif digit == 2:
        line((left, y0), (x1, y0), (x1, ym), (x0, ym), (x0, y1), (right, y1))
    elif digit == 3:
        line((left, y0), (x1, y0), (x1, ym), (W * 0.22, ym))
        line((W * 0.22, ym), (x1, ym), (x1, y1), (left, y1))
    elif digit == 4:
        cross = H * 0.68
        line((x0, 0), (x0, cross), (W, cross))
        d.rectangle(((W - THICK) * SS, 0, W * SS, H * SS), fill=color)
    elif digit == 5:
        line((right, y0), (x0, y0), (x0, ym), (x1, ym), (x1, y1), (left, y1))
    elif digit in (6, 9):
        line((right, y0), (x0, y0), (x0, y1), (x1, y1), (x1, ym), (x0, ym))
    elif digit == 7:
        line((left, y0), (x1, y0), (x1, H * 0.30), (W * 0.38, H))
    elif digit == 8:
        box(0, 0, W, ym + THICK / 2, R - 6)
        box(0, ym - THICK / 2, W, H, R - 6)
    img = shrink(img)
    if digit == 9:
        img = img.rotate(180)
    cell = Image.new("RGBA", (CELL, H))
    cell.alpha_composite(img, ((CELL - W) // 2, 0))
    return cell


def digits(color):
    return [glyph(d, color) for d in range(10)]


def time(glyphs, top, source):
    return row(LEFT, top, 2 * CELL, glyphs[0].height, [number(glyphs, 2, 0, 0, source, pad=True, auto=True)])


def tint(node):
    m = node["meta"]
    return {**node, "meta": m[:4] + bytes([FILL_SLOT, 0, 0, 4]) + m[8:]}


def band_top(k):
    return S - BAND * k


def screens():
    white, black = digits((255, 255, 255, 255)), digits((0, 0, 0, 255))
    slices = {}

    def dark_digits(k):
        """The dark numerals inside band `k` (1 is the lowest)."""
        top = band_top(k)
        for row_top, source in zip(TOPS, (HOUR, MINUTE)):
            a, b = max(top, row_top), min(top + BAND, row_top + H)
            if a < b:
                cut = (a - row_top, b - row_top)
                if cut not in slices:
                    slices[cut] = [g.crop((0, cut[0], CELL, cut[1])) for g in black]
                yield time(slices[cut], a, source)

    strip = Image.new("RGBA", (S, BAND), FILL + (255,))
    block = Image.new("RGBA", (S, BAND * 5), FILL + (255,))
    main = [image(Image.new("RGBA", (S, S), (0, 0, 0, 255)), 0, 0), time(white, TOPS[0], HOUR),
            time(white, TOPS[1], MINUTE)]

    def add(node, conditions):
        main.append({**node, "when": conditions})

    # Seconds come as two digits. Once a ten is complete, one block of 5 bands covers it ...
    for ten in range(1, 6):
        conditions = [(SEC_TENS, GTE, ten)]
        add(tint(image(block, 0, band_top(5 * ten))), conditions)
        for k in range(5 * ten - 4, 5 * ten + 1):
            for node in dark_digits(k):
                add(node, conditions)
    # ... and the bands of the running ten come one by one.
    for ten in range(6):
        for n in range(1, 5):
            k = 5 * ten + n
            conditions = [(SEC_TENS, GTE, ten), (SEC_TENS, LTE, ten), (SEC_ONES, GTE, STEP * n)]
            add(tint(image(strip, 0, band_top(k))), conditions)
            for node in dark_digits(k):
                add(node, conditions)

    dim = digits((150, 150, 150, 255))
    aod = [image(Image.new("RGBA", (S, S), (0, 0, 0, 255)), 0, 0), time(dim, TOPS[0], HOUR),
           time(dim, TOPS[1], MINUTE)]
    return main, aod


def render(nodes, hour, minute, second):
    """What the watch should show: for the preview pictures and the thumbnail."""
    values = {HOUR: hour, MINUTE: minute, SEC_TENS: second // 10, SEC_ONES: second % 10}
    img = Image.new("RGBA", (S, S), (0, 0, 0, 255))
    test = {EQ: lambda a, b: a == b, GTE: lambda a, b: a >= b, LTE: lambda a, b: a <= b}

    def paste(sprite, x, y):
        layer = Image.new("RGBA", (S, S))
        layer.paste(sprite, (x, y))
        img.alpha_composite(layer)

    for node in nodes:
        if not all(test[op](values[source], value) for source, op, value in node.get("when", [])):
            continue
        if node["tag"] == 0x68:
            x, y, _, _ = node["frame"]
            child = node["children"][0]
            for c in f"{values[child['meta'][9]]:02d}":
                paste(child["frames"][int(c)], x, y)
                x += child["frames"][int(c)].width
        else:
            paste(node["frames"][0], node["x"], node["y"])
    return img.convert("RGB")


def main():
    face, aod = screens()
    shot = render(face, 10, 9, 30)
    data = build("Flux", face, aod, shot.resize((270, 270), Image.LANCZOS).convert("RGBA"))
    (OUT / "flux.bin").write_bytes(data)
    shot.save(OUT / "flux-preview.png")
    sheet = Image.new("RGB", (4 * S + 30, S), (80, 80, 80))
    for i, moment in enumerate(((10, 9, 0), (12, 34, 18), (23, 58, 40), (6, 47, 59))):
        sheet.paste(render(face, *moment), (i * (S + 10), 0))
    sheet.save(OUT / "flux-preview-seconds.png")
    print(f"flux.bin {len(data)} bytes, {len(face)} layers")


if __name__ == "__main__":
    main()
