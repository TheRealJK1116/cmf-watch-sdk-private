"""Recolours your own download of "Vernier" (a CMF Watch Pro 2 face by Mehadi, from the FMC store): black background,
white seconds dot, and the band, pointer line and heart in the colour chosen on the watch (long press the face, gear,
Colour). The face is its author's, so neither it nor anything made from it belongs in this repository.

Run: python watchface/vernier.py <downloaded Vernier .bin> [output]     (needs Pillow and lz4)

It changes the pictures of that file and adds one layer for the band; positions, numbers and conditions stay."""

import struct
import sys
import zlib
from pathlib import Path

import lz4.block
from PIL import Image, ImageChops, ImageDraw

from build import RGB565, RGB565A, S, encode, image, tint, tlv

ORANGE = (255, 65, 8)  # the watch's colour 1; it repaints flagged pictures, keeping their alpha
BLACK = (0, 0, 0, 255)
CONTAINERS = (0x20, 0x21, 0x22, 0x28, 0x30, 0x60, 0x70)
HOUR, MINUTE, SECOND, DAY = 0x01, 0x0B, 0x12, 0x17


def crc(data):
    return zlib.crc32(data, 0xFFFFFFFF) ^ 0xFFFFFFFF


def walk(data):
    """(tag, value) of each node."""
    at = 0
    while at < len(data):
        tag, length = struct.unpack_from("<BH", data, at)
        yield tag, data[at + 3:at + 3 + length]
        at += 3 + length


class Face:
    def __init__(self, data):
        if data[-36:] != data[:36] or data[36] != 0x20:
            raise SystemExit("not a watch face file")
        self.data, self.name = data, data[8:23]
        length = struct.unpack_from("<H", data, 37)[0]
        self.tree = data[39:39 + length]
        self.resources, at = {}, 39 + length  # by their offset in the file
        while at < len(data) - 36:
            size = 8 + struct.unpack_from("<I", data, at + 4)[0]
            self.resources[at] = data[at:at + size]
            at += size
        self.order = list(self.resources)

    def picture(self, at):
        head, size = struct.unpack_from("<II", self.resources[at])
        cf, w, h = head & 31, head >> 10 & 0x7FF, head >> 21
        step = 3 if cf == RGB565A else 2
        raw = lz4.block.decompress(self.resources[at][8:], uncompressed_size=w * h * step)
        out = bytearray()
        for i in range(0, len(raw), step):
            v = raw[i] | raw[i + 1] << 8
            out += bytes(((v >> 11) * 255 // 31, (v >> 5 & 63) * 255 // 63, (v & 31) * 255 // 31,
                          raw[i + 2] if step == 3 else 255))
        return Image.frombytes("RGBA", (w, h), bytes(out))

    def replace(self, at, img, cf):
        data = encode(img, cf)
        self.resources[at] = struct.pack("<II", cf | img.width << 10 | img.height << 21, len(data)) + data

    def append(self, img, cf):
        at = max(self.order) + 1  # any new key; real offsets are worked out on writing
        self.order.append(at)
        self.replace(at, img, cf)
        return at

    def refs(self, struct_body, tag):
        """The resource keys a struct (tag 1) or preview (tag 8) shows, and where its reference starts."""
        at = 18 if tag == 1 else 5
        if struct_body[at:at + 1] != b"\x61":
            return [], at
        count, first = struct.unpack_from("<HI", struct_body, at + 1)
        i = self.order.index(first)
        return self.order[i:i + count], at

    def pack(self):
        offsets, at = {}, 39 + len(self.tree)
        for key in self.order:
            offsets[key] = at
            at += len(self.resources[key])

        def rewrite(nodes):
            out = b""
            for tag, value in walk(nodes):
                if tag in CONTAINERS:
                    value = rewrite(value)
                elif tag in (1, 8):
                    keys, ref = self.refs(value, tag)
                    if keys:
                        sizes = [len(self.resources[k]) & 0xFFFF for k in keys]
                        value = (value[:ref + 3] + struct.pack(f"<I{len(keys)}H", offsets[keys[0]], *sizes)
                                 + value[ref + 7 + 2 * len(keys):])
                out += tlv(tag, value)
            return out

        body = tlv(0x20, rewrite(self.tree))
        blob = b"".join(self.resources[k] for k in self.order)
        head = struct.pack("<I15sBIII", 1, self.name, self.data[23], 36 + len(body) + len(blob), len(blob), crc(blob))
        head = struct.pack("<I", crc(head + body)) + head
        return head + body + blob + head

    def screens(self):
        """Per screen, its layers: tag, position, source, resource keys, conditions, digit format and pivot."""
        out = []
        for _, screen in walk(self.tree):
            layers = []
            for tag, node in walk(screen):
                if tag not in (0x30, 0x60, 0x70):
                    continue
                layer = {"tag": tag, "when": []}
                for kind, value in walk(node):
                    if kind == 1:
                        layer["x"], layer["y"] = struct.unpack_from("<hh", value)
                        layer["source"] = value[13]
                        layer["keys"] = self.refs(value, 1)[0]
                    elif kind == 2:
                        layer["when"] = [(value[1 + 5 * i], value[2 + 5 * i],
                                          int.from_bytes(value[3 + 5 * i:6 + 5 * i], "little")) for i in range(value[0])]
                    elif kind == 0x40:
                        layer["format"] = value[0]
                    elif kind == 5:
                        layer["pivot"] = struct.unpack_from("<HH", value, 1)
                layers.append(layer)
            out.append(layers)
        return out


def colours_of(img):
    return list(zip(*[iter(img.tobytes())] * 4))


def pixels(img, change):
    out = img.copy()
    out.putdata([change(p) for p in colours_of(img)])
    return out


def orange(p):
    return p[0] > p[1] + 4


def light(p):
    return p[0] + p[1] + p[2]


def on_black(img, ground):
    """Shapes drawn over `ground`, redrawn over black with the same soft edges."""
    ink = max(colours_of(img), key=light)

    def change(p):
        cover = max(0.0, min(1.0, (light(p) - light(ground)) / max(1, light(ink) - light(ground))))
        return (*(round(c * cover) for c in ink[:3]), 255)

    return pixels(img, change)


def ticks_only(img, ground):
    """A tile of the scale without its background, so that the band shows through from below."""
    near = lambda x, y: [img.getpixel((i, j)) for i in range(max(0, x - 2), min(img.width, x + 3))
                         for j in range(max(0, y - 2), min(img.height, y + 3))]
    out = Image.new("RGBA", img.size)
    for y in range(img.height):
        for x in range(img.width):
            p = img.getpixel((x, y))
            if orange(p) or light(p) - light(ground) <= 6:
                continue
            ink = max((q for q in near(x, y) if not orange(q)), key=light)
            cover = min(1.0, (light(p) - light(ground)) / max(1, light(ink) - light(ground)))
            out.putpixel((x, y), (*ink[:3], round(255 * cover)))
    return out


def accented(img, strength=1.0):
    return pixels(img, lambda p: (*ORANGE, round(p[3] * strength)))


def round_screen():
    """The screen's circle. The watch shows the square around it too when choosing a colour, so nothing coloured may
    reach past it."""
    mask = Image.new("L", (S * 4, S * 4))
    ImageDraw.Draw(mask).ellipse((0, 0, S * 4 - 1, S * 4 - 1), fill=255)
    return mask.resize((S, S), Image.LANCZOS)


def convert(face):
    main, aod = face.screens()
    back = main[0]["keys"][0]
    original = face.picture(back)
    if original.size != (S, S) or not orange(original.getpixel((S - 1, S // 2))):
        raise SystemExit("this is not the Vernier face this script was written for")
    ground = original.getpixel((0, 0))

    # the band, with its shadow as transparency, becomes a layer of its own
    full = original.getpixel((S - 1, S // 2))
    band = pixels(original, lambda p: (*ORANGE, round(255 * min(1.0, max(0, p[0] - ground[0]) / (full[0] - ground[0]))))
                  if orange(p) else (0, 0, 0, 0))
    band.putalpha(ImageChops.multiply(band.getchannel("A"), round_screen()))
    box = band.getchannel("A").getbbox()
    band = band.crop(box)
    # black, keeping the thin ring around the hour
    face.replace(back, pixels(original, lambda p: p if not orange(p) and light(p) > 90 else BLACK), RGB565)

    tinted, done = set(), set()
    for layer in main:
        first = layer["keys"][0]
        img = face.picture(first)
        if layer["tag"] == 0x70:  # the dot
            face.replace(first, pixels(img, lambda p: (255, 255, 255, p[3])), RGB565A)
        elif layer["source"] == HOUR and layer["tag"] == 0x30:
            for key in layer["keys"]:
                tile = face.picture(key)
                face.replace(key, on_black(tile, tile.getpixel((0, 0))), RGB565)
        elif layer["source"] == MINUTE and len(layer["keys"]) == 5:  # the tiles of ticks, the only opaque ones left
            for key in layer["keys"]:
                if key not in done and struct.unpack_from("<I", face.resources[key])[0] & 31 == RGB565:
                    face.replace(key, ticks_only(face.picture(key), ground), RGB565A)
                    done.add(key)
        elif layer["tag"] == 0x30 and len(layer["keys"]) == 1:
            warm = [p for p in colours_of(img) if p[3] > 200 and p[0] > p[2] + 100]
            if warm and first not in tinted:  # the pointer line and the heart
                face.replace(first, accented(img), RGB565A)
                tinted.add(first)

    # always-on has no band; its dim yellow line and minute take the same colour, as dim as they were
    for layer in aod:
        img = face.picture(layer["keys"][0])
        warm = [p for p in colours_of(img) if p[3] > 200 and p[0] > p[2] + 100]
        if warm and struct.unpack_from("<I", face.resources[layer["keys"][0]])[0] & 31 == RGB565A:
            for key in layer["keys"]:
                if key not in tinted:
                    face.replace(key, accented(face.picture(key), max(p[0] for p in warm) / 255), RGB565A)
                    tinted.add(key)

    face.tree = retree(face, face.tree, tinted, image(band, box[0], box[1]), face.append(band, RGB565A))
    return face


def retree(face, tree, tinted, band, band_key):
    """Marks the layers that show tinted pictures, and puts the band right above the background."""
    def flag(value):
        keys = face.refs(value, 1)[0]
        if not keys or keys[0] not in tinted:
            return value
        meta = tint({"meta": value[4:18]})["meta"]
        return value[:4] + meta + value[18:]

    def rewrite(nodes, screen=0):
        out, placed = b"", False
        for tag, value in walk(nodes):
            if tag in CONTAINERS:
                value = rewrite(value, tag if tag in (0x21, 0x22) else screen)
            elif tag == 1:
                value = flag(value)
            out += tlv(tag, value)
            if tag == 0x30 and screen == 0x21 and not placed:
                meta = tint(band)["meta"]
                ref = struct.pack("<BHIH", 0x61, 1, band_key, 0)  # offset and size are filled in by pack()
                out += tlv(0x30, tlv(1, struct.pack("<hh", band["x"], band["y"]) + meta + ref))
                placed = True
        return out

    return rewrite(tree)


def render(face, screen, values, accent=None):
    img = Image.new("RGBA", (S, S), BLACK)
    flagged = set()
    for tag, node in walk(dict_of_screens(face)[screen]):
        for kind, value in walk(node) if tag in (0x30, 0x60, 0x70) else ():
            if kind == 1 and value[11] == 4:
                flagged.update(face.refs(value, 1)[0])
    for layer in face.screens()[screen]:
        shown = {}
        for source, op, wanted in layer["when"]:  # "equals" conditions on one source are alternatives
            now = values.get(source, 0)
            if op == 1:
                shown[source] = shown.get(source, False) or now == wanted
            elif (op == 2 and now == wanted) or (op == 4 and now >= wanted) or (op == 5 and now < wanted):
                shown[-1] = False
        if not all(shown.values()):
            continue

        def get(key):
            p = face.picture(key)
            return pixels(p, lambda c: (*accent, c[3])) if accent and key in flagged else p

        sheet = Image.new("RGBA", (S, S))
        keys = layer["keys"]
        if layer["tag"] == 0x60:
            digits = str(values[layer["source"]]).zfill(layer["format"] & 0x7F if layer["format"] & 0x80 else 0)
            x = layer["x"]
            for c in digits:
                p = get(keys[int(c)])
                sheet.paste(p, (x, layer["y"]))
                x += p.width
        elif layer["tag"] == 0x70:
            sheet.paste(get(keys[0]), (layer["x"], layer["y"]))
            px, py = layer["pivot"]
            sheet = sheet.rotate(-6 * values[layer["source"]], Image.BICUBIC, center=(layer["x"] + px, layer["y"] + py))
        else:
            key = keys[values.get(layer["source"], 0) % len(keys)] if len(keys) > 1 else keys[0]
            sheet.paste(get(key), (layer["x"], layer["y"]))
        img.alpha_composite(sheet)
    return img


def dict_of_screens(face):
    return [value for _, value in walk(face.tree)]


def sample(hour, minute, second, day, weekday, bpm):
    return {HOUR: hour, MINUTE: minute, 0x0D: minute % 10, SECOND: second, DAY: day, 0x18: weekday, 0x1A: bpm}


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    source = Path(sys.argv[1]).read_bytes()
    out = Path(sys.argv[2] if len(sys.argv) > 2 else "vernier-mine.bin")
    face = Face(source)
    if face.pack() != source:
        raise SystemExit("this file is laid out in a way the script cannot rewrite safely")
    convert(face)
    # the pictures the watch's face list shows
    shot = render(face, 0, sample(19, 34, 52, 30, 3, 72)).resize((270, 270), Image.LANCZOS)
    for screen in dict_of_screens(face):
        for tag, node in walk(screen):
            if tag == 0x28:
                for kind, value in walk(node):
                    if kind == 8:
                        face.replace(face.refs(value, 8)[0][0], shot, RGB565A)
    data = face.pack()
    out.write_bytes(data)
    print(f"{out}: {len(data)} bytes")


if __name__ == "__main__":
    main()
