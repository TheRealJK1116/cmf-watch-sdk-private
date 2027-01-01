"""Builds dial.bin, a stock watch face for the CMF Watch Pro 2, and preview pictures of it.

Run: python watchface/build.py <dir with inter-latin-500-normal.woff>   (needs Pillow and lz4)
Font: Inter Medium (SIL OFL 1.1), npm @fontsource/inter 5.2.8.

File layout: fmc's docs/cmf-protocol.md and cmf-watch-utils' watchface.md (both reverse-engineered); node shapes as
fmc's editor writes them. The watch feeds every live value itself."""

import math
import struct
import sys
import zlib
from pathlib import Path

import lz4.block
from PIL import Image, ImageDraw, ImageFont

FONT = str(Path(sys.argv[1]) / "inter-latin-500-normal.woff") if len(sys.argv) > 1 else ""
if not Path(FONT).is_file():
    FONT = ""  # imported by another face, whose arguments these are
OUT = Path(__file__).parent
S, C, SS = 466, 233, 4

INK, WHITE, GREY = (255, 224, 216), (255, 255, 255), (130, 130, 130)
# Everything coloured is drawn in one colour and marked for the watch to repaint in the colour chosen in its face
# editor (long press the face, gear, Colour). The repaint keeps each pixel's alpha, so the dark shades are alpha.
ACCENT = (255, 65, 8)  # the watch's colour 1, its own orange (0xFA01, fw/wp2-core/src/accent.rs)
ACCENT_SLOT = 1
FULL, WELL, TRACK = ACCENT + (255,), ACCENT + (68,), ACCENT + (84,)

# live-value ids (fmc docs, "Data-source ids")
HOUR, MINUTE, HOUR_HAND, MINUTE_HAND, SECOND_HAND, WEEKDAY = 0x01, 0x0B, 0x0A, 0x0E, 0x72, 0x18
STEPS, HEART, CALORIES_PCT, BATTERY = 0x19, 0x1A, 0x26, 0x24
RGB565, RGB565A, ALPHA4 = 4, 5, 13  # ALPHA4: a shape only, coloured by the widget's meta


# ---------------------------------------------------------------- drawing

def canvas(w, h, color=(0, 0, 0, 0)):
    return Image.new("RGBA", (w * SS, h * SS), color)


def shrink(img):
    return img.resize((img.width // SS, img.height // SS), Image.LANCZOS)


def polar(r, deg, cx=C, cy=C):
    """Clock degrees: 0 = 12 o'clock, clockwise. In supersampled pixels."""
    a = math.radians(deg)
    return (cx + r * math.sin(a)) * SS, (cy - r * math.cos(a)) * SS


def sector(d, r0, r1, a0, a1, color, cx=C, cy=C):
    n = max(2, int(abs(a1 - a0)) * 2)
    at = [a0 + (a1 - a0) * i / n for i in range(n + 1)]
    d.polygon([polar(r1, a, cx, cy) for a in at] + [polar(r0, a, cx, cy) for a in reversed(at)], fill=color)


def disc(d, x, y, r, color):
    d.ellipse(((x - r) * SS, (y - r) * SS, (x + r) * SS, (y + r) * SS), fill=color)


def font(cap):
    size = cap * SS
    while True:
        f = ImageFont.truetype(FONT, size)
        if -f.getbbox("H", anchor="ls")[1] >= cap * SS:
            return f
        size += 1


BIG, VALUE, SMALL, LABEL, TINY = [(cap, font(cap) if FONT else None) for cap in (30, 21, 17, 15, 13)]


def text(s, style, color, track=2, width=None):
    """`s` in a box as high as cap + 4; `width` centres it in a fixed cell."""
    cap, f = style
    advance = [f.getlength(c) / SS + track for c in s]
    natural = math.ceil(sum(advance)) - track + 2
    w = width or natural
    img = canvas(w, cap + 4)
    d = ImageDraw.Draw(img)
    x = (w - natural) / 2 + 1
    for c, a in zip(s, advance):
        d.text((x * SS, (cap + 2) * SS), c, font=f, fill=color, anchor="ls")
        x += a
    return shrink(img)


def digits(style, color, tabular=False):
    width = max(text(c, style, color).width for c in "0123456789") if tabular else None
    return [text(c, style, color, width=width) for c in "0123456789"]


def heart(color):
    img = canvas(30, 26)
    d = ImageDraw.Draw(img)
    for cx in (8.2, 21.8):
        disc(d, cx, 8.6, 7.6, color)
    d.polygon([(x * SS, y * SS) for x, y in ((1.9, 13), (15, 8), (28.1, 13), (15, 25.6))], fill=color)
    return shrink(img)


def tinted():
    """The coloured parts that never move."""
    img = canvas(S, S)
    d = ImageDraw.Draw(img)
    # fine ticks from 8 o'clock over the top to 2 o'clock, square markers
    for deg in range(240, 421, 6):
        d.line([polar(180, deg), polar(207, deg)], fill=FULL, width=3 * SS)
    for deg in (240, 300, 0, 60):
        x, y = (v / SS for v in polar(218, deg))
        d.rectangle(((x - 4) * SS, (y - 4) * SS, (x + 4) * SS, (y + 4) * SS), fill=FULL)
    # the calorie track: its whole length, 2 to 8 o'clock, is the goal set on the watch
    for i in range(15):
        sector(d, 182, 207, 60 + 12 * i + 1, 60 + 12 * i + 11, TRACK)
    # inside r = 226: the glass is round, and the first KCAL reached past what it shows
    word = text("KCAL", TINY, FULL, track=3)
    big = word.resize((word.width * SS, word.height * SS), Image.BICUBIC).rotate(30, Image.BICUBIC, expand=True)
    x, y = polar(217, 150)
    img.alpha_composite(big, (int(x - big.width / 2), int(y - big.height / 2)))
    # complications
    disc(d, C - 97, C, 61, WELL)
    disc(d, C, C + 104, 61, WELL)
    sector(d, 43, 61, -135, 135, WELL, cx=C + 97)
    return shrink(img)


def labels():
    img = Image.new("RGBA", (S, S))
    put_centre(img, heart(INK), C - 97, C - 24)
    put_centre(img, text("BATT", LABEL, INK), C + 97, C + 49)
    put_centre(img, text("STEPS", LABEL, INK), C, C + 128)
    return img.crop(img.getbbox()), img.getbbox()[:2]


def put_centre(img, sprite, x, y):
    img.alpha_composite(sprite, (x - sprite.width // 2, y - sprite.height // 2))


def calorie_fill():
    """The lit goal arc. The watch clips it to the share of the calorie goal reached."""
    img = canvas(414, 414)
    d = ImageDraw.Draw(img)
    for i in range(15):
        sector(d, 182, 207, 60 + 12 * i + 1, 60 + 12 * i + 11, FULL, cx=207, cy=207)
    return shrink(img)


def battery_fill():
    img = canvas(122, 122)
    sector(ImageDraw.Draw(img), 43, 61, -135, 135, FULL, cx=61, cy=61)
    return shrink(img)


def percent_sign():
    """Small, on the baseline of the digits, in a box as high as theirs."""
    small = text("%", TINY, INK)
    img = Image.new("RGBA", (small.width + 1, VALUE[0] + 4))
    img.alpha_composite(small, (1, VALUE[0] - TINY[0]))
    return img


def hand(length, width, tail, color):
    """Points up. Returns (image, pivot). A thin stem near the centre, `width` from radius 22 out."""
    w = max(width, 6) + 4
    h = length + max(tail, 6) + 2
    px, py = w // 2, length + 1
    img = canvas(w, h)
    d = ImageDraw.Draw(img)

    def bar(r0, r1, bw):
        d.rectangle(((px - bw / 2) * SS, (py - r1) * SS, (px + bw / 2) * SS - 1, (py - r0) * SS), fill=color)

    bar(-tail, 22, min(width, 6))
    bar(22, length, width)
    return shrink(img), (px, py)


def cap(color):
    img = canvas(20, 20)
    d = ImageDraw.Draw(img)
    disc(d, 10, 10, 9, color)
    disc(d, 10, 10, 3, (0, 0, 0))
    return shrink(img)


# ---------------------------------------------------------------- the face as data

def meta(w=0, h=0, source=0, top=0):
    return struct.pack("<HH5B", w, h, 0, 0, 0, 0, 0) + bytes([source, 0]) + top.to_bytes(3, "little")


def tint(node):
    """Marks a widget's pictures as taking the colour chosen on the watch; ACCENT_SLOT until one is."""
    m = node["meta"]
    return {**node, "meta": m[:4] + bytes([ACCENT_SLOT, 0, 0, 4]) + m[8:]}


def image(frames, x, y, source=0, w=None, auto=False):
    frames = frames if isinstance(frames, list) else [frames]
    w, h = (0x8000, 0) if auto else frames[0].size
    return {"tag": 0x30, "x": x, "y": y, "meta": meta(w, h, source), "frames": frames}


def number(glyphs, count, x, y, source, pad=False, auto=False):
    return {"tag": 0x60, "x": x, "y": y, "meta": meta(0x8000 if auto else 0, 0, source, 100000),
            "frames": glyphs, "fmt": count | (0x80 if pad else 0)}


def row(x, y, w, h, children):
    """A group that centres its auto children side by side: how a number of 1..5 digits stays centred."""
    return {"tag": 0x68, "frame": (x, y, w, h), "children": children}


def ring(fill, x, y, source, start, end, width):
    d = fill.width
    return {"tag": 0x81, "x": x, "y": y, "meta": meta(d, d, source, 100), "frames": [fill],
            "arc": struct.pack("<iihhH", 0, 100, start * 10, end * 10, width) + bytes.fromhex("010068")}


def hand_node(art, source):
    img, (px, py) = art
    return {"tag": 0x70, "x": C - px, "y": C - py, "meta": meta(source=source, top=60), "frames": [img],
            "pivot": (px, py)}


def time_nodes(color, y):
    nums = digits(BIG, color, tabular=True)
    colon = text(":", BIG, color)
    w, h = nums[0].size
    top = y - h // 2
    left = C - colon.width // 2
    days = [text(s, SMALL, color, width=70) for s in ("SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT")]
    return [number(nums, 2, left - 2 * w, top, HOUR, pad=True),
            image(colon, left, top),
            number(nums, 2, left + colon.width, top, MINUTE, pad=True),
            image(days, C - 35, y + 40 - days[0].height // 2, WEEKDAY)]


def screens():
    value = digits(VALUE, INK)
    h = value[0].height
    percent = percent_sign()
    words, at = labels()
    main = [
        image(Image.new("RGBA", (S, S), (0, 0, 0, 255)), 0, 0),
        tint(image(tinted(), 0, 0)),
        image(words, *at),
        tint(ring(calorie_fill(), C - 207, C - 207, CALORIES_PCT, 60, 240, 26)),
        tint(ring(battery_fill(), C + 97 - 61, C - 61, BATTERY, -135, 135, 19)),
        row(C - 97 - 61, C + 18 - h // 2, 122, h, [number(value, 3, 0, 0, HEART, auto=True)]),
        row(C + 97 - 61, C + 2 - h // 2, 122, h,
            [number(value, 3, 0, 0, BATTERY, auto=True), image(percent, 0, 0, auto=True)]),
        row(C - 61, C + 96 - h // 2, 122, h, [number(value, 5, 0, 0, STEPS, auto=True)]),
        *time_nodes(INK, 117),
        hand_node(hand(100, 14, 38, WHITE), HOUR_HAND),
        hand_node(hand(174, 9, 0, WHITE), MINUTE_HAND),
        tint(hand_node(hand(228, 3, 38, FULL), SECOND_HAND)),
        tint(image(cap(FULL), C - 10, C - 10)),
    ]
    aod = [
        image(Image.new("RGBA", (S, S), (0, 0, 0, 255)), 0, 0),
        *time_nodes(GREY, 117),
        hand_node(hand(100, 8, 38, GREY), HOUR_HAND),
        hand_node(hand(174, 5, 0, GREY), MINUTE_HAND),
    ]
    return main, aod


# ---------------------------------------------------------------- rendering (for the preview pictures)

def render(nodes, v):
    img = Image.new("RGBA", (S, S), (0, 0, 0, 255))

    def digits_of(n):
        value = v[n["meta"][9]]
        count = n["fmt"] & 0x7F
        s = str(value).zfill(count) if n["fmt"] & 0x80 else str(value)
        return [n["frames"][int(c)] for c in s[-count:]]

    def paste(sprite, x, y):
        layer = Image.new("RGBA", (S, S))
        layer.paste(sprite, (x, y))
        img.alpha_composite(layer)

    for n in nodes:
        source = n.get("meta", bytes(14))[9]
        if n["tag"] == 0x68:
            x, y, w, _ = n["frame"]
            parts = []
            for child in n["children"]:
                parts += digits_of(child) if child["tag"] == 0x60 else child["frames"]
            x += (w - sum(p.width for p in parts)) // 2
            for p in parts:
                paste(p, x, y)
                x += p.width
        elif n["tag"] == 0x60:
            x = n["x"]
            for p in digits_of(n):
                paste(p, x, n["y"])
                x += p.width
        elif n["tag"] == 0x81:
            start, end = (t / 10 for t in struct.unpack_from("<hh", n["arc"], 8))
            sweep = (end - start) * min(max(v[source], 0), 100) / 100
            fill = n["frames"][0]
            mask = Image.new("L", (fill.width * SS, fill.height * SS))
            if sweep > 0:
                ImageDraw.Draw(mask).pieslice((0, 0, mask.width - 1, mask.height - 1), start - 90,
                                              start - 90 + sweep, fill=255)
            clipped = fill.copy()
            clipped.putalpha(Image.composite(fill.getchannel("A"), Image.new("L", fill.size), shrink(mask)))
            paste(clipped, n["x"], n["y"])
        elif n["tag"] == 0x70:
            turns = v[source] / 60
            px, py = n["pivot"]
            layer = Image.new("RGBA", (S, S))
            layer.paste(n["frames"][0], (C - px, C - py))
            img.alpha_composite(layer.rotate(-360 * turns, Image.BICUBIC, center=(C, C)))
        else:
            frames = n["frames"]
            paste(frames[v.get(source, 0) % len(frames)] if len(frames) > 1 else frames[0], n["x"], n["y"])
    return img.convert("RGB")


def values(hour, minute, second, day, bpm, battery, steps, kcal_pct):
    return {HOUR: hour, MINUTE: minute, HOUR_HAND: hour % 12 * 5 + minute / 12, MINUTE_HAND: minute + second / 60,
            SECOND_HAND: second, WEEKDAY: day, HEART: bpm, BATTERY: battery, STEPS: steps,
            CALORIES_PCT: kcal_pct}


# ---------------------------------------------------------------- the file

def encode(img, cf):
    out = bytearray()
    if cf == ALPHA4:  # two pixels a byte, high nibble first; widths are even, so rows need no padding
        a = [(v + 8) // 17 for v in img.tobytes()]
        return lz4.block.compress(bytes(a[i] << 4 | a[i + 1] for i in range(0, len(a), 2)),
                                  mode="high_compression", store_size=False)
    for r, g, b, a in img.convert("RGBA").getdata():
        out += struct.pack("<H", (r >> 3) << 11 | (g >> 2) << 5 | b >> 3)
        if cf == RGB565A:
            out.append(a)
    # a raw LZ4 block; this compressor keeps the end-of-block rules the watch's decoder insists on
    return lz4.block.compress(bytes(out), mode="high_compression", store_size=False)


def tlv(tag, value):
    return struct.pack("<BH", tag, len(value)) + value


def when(node):
    """A visibility condition (tag 0x02): the widget shows while every (source, op, value) holds."""
    conditions = node.get("when")
    if not conditions:
        return b""
    return tlv(0x02, bytes([len(conditions)]) + b"".join(
        bytes([source, op]) + value.to_bytes(3, "little") for source, op, value in conditions))


def build(name, main, aod, thumbnail):
    resources, placed = [], {}

    def place(frames, cf):
        key = tuple(id(f) for f in frames)
        if key not in placed:
            placed[key] = len(resources)
            for f in frames:
                data = encode(f, cf)
                resources.append((struct.pack("<II", cf | f.width << 10 | f.height << 21, len(data)) + data))
        return placed[key]

    def tree(offsets):
        def ref(frames, cf):
            at = place(frames, cf)
            sizes = [len(r) & 0xFFFF for r in resources[at:at + len(frames)]]
            return struct.pack("<BHI", 0x61, len(frames), offsets[at] if offsets else 0) + struct.pack(
                f"<{len(sizes)}H", *sizes)

        def node(n):
            if n["tag"] == 0x68:
                x, y, w, h = n["frame"]
                frame = struct.pack("<HHHHB", x, y, w, h, 2) + bytes(12)  # 2: centre along the row
                return tlv(0x68, tlv(0x48, frame) + when(n) + b"".join(node(c) for c in n["children"]))
            first = n["frames"][0]
            full = first.mode == "RGBA" and first.size == (S, S) and first.getextrema()[3][0] == 255
            cf = ALPHA4 if first.mode == "L" else RGB565 if full else RGB565A
            body = tlv(0x01, struct.pack("<hh", n["x"], n["y"]) + n["meta"] + ref(n["frames"], cf)) + when(n)
            if "fmt" in n:
                body += tlv(0x40, bytes([n["fmt"]]))
            if "pivot" in n:
                body += tlv(0x05, struct.pack("<BHH", 1, *n["pivot"]))
            if "arc" in n:
                body += tlv(0x5B, n["arc"])
            return tlv(n["tag"], body)

        def screen(tag, nodes, title):
            preview = tlv(0x28, tlv(0x08, bytes(5) + ref([thumbnail], RGB565)))
            return tlv(tag, title + preview + b"".join(node(n) for n in nodes))

        return (screen(0x21, main, tlv(0x86, name.encode().ljust(64, b"\0"))) + screen(0x22, aod, b""))

    size = len(tree(None))  # first pass places the pictures; the tree's size does not depend on the offsets
    offsets, at = [], 36 + 3 + size
    for r in resources:
        offsets.append(at)
        at += len(r)
    body = tlv(0x20, tree(offsets))
    blob = b"".join(resources)

    def crc(data):  # CRC-32 with initial value 0 and no final xor
        return zlib.crc32(data, 0xFFFFFFFF) ^ 0xFFFFFFFF

    header = struct.pack("<I15sBIII", 1, name.encode(), 0x0A, 36 + len(body) + len(blob), len(blob), crc(blob))
    header = struct.pack("<I", crc(header + body)) + header
    return header + body + blob + header


def main():
    face, aod = screens()
    sample = values(10, 10, 30, 2, 98, 80, 6543, 70)
    shot = render(face, sample)
    data = build("Ember", face, aod, shot.resize((270, 270), Image.LANCZOS).convert("RGBA"))
    (OUT / "dial.bin").write_bytes(data)
    shot.save(OUT / "preview.png")
    render(face, values(23, 59, 45, 6, 188, 100, 99999, 100)).save(OUT / "preview-full.png")
    render(face, values(0, 0, 0, 0, 0, 1, 0, 0)).save(OUT / "preview-empty.png")
    render(aod, sample).save(OUT / "preview-aod.png")
    print(f"dial.bin {len(data)} bytes")


if __name__ == "__main__":
    main()
