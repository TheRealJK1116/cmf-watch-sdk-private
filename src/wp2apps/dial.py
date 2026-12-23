"""Installs a stock watch face (.bin) over the stock protocol, on the session `install` already uses.

Protocol: cmf-watch-utils (`wf-flash`), reverse-engineered. init1 `0x8052`, init2 `0x9075` (old id, new id, size), then
the watch pulls the file (`0xA064` offset, length -> `0x9064` frames, in the clear) and ends with `0xA065` and a result
byte. Everything goes to the data characteristic."""

import asyncio
import hashlib
import struct
import zlib

from .link import HEAD, HEADER, SYSTEM, decrypt, frame

DATA_W = "02f00000-0000-0000-0000-00000000ffe1"
CHUNK = 160  # file bytes per frame, as cmf-watch-utils sends them
OK, NOT_ACTIVATED = 1, 0x0A


def face_name(data: bytes) -> str:
    """The name of a watch face file; raises unless header, footer and both checksums agree."""
    if len(data) < 75 or data[4:8] != b"\x01\x00\x00\x00" or data[-36:] != data[:36]:
        raise ValueError("not a watch face file")
    size, resources, resources_crc = struct.unpack_from("<III", data, 24)
    tree = 3 + struct.unpack_from("<H", data, 37)[0]

    def crc(part: bytes) -> int:
        return zlib.crc32(part, 0xFFFFFFFF) ^ 0xFFFFFFFF

    if size != len(data) - 36 or 36 + tree + resources != size or crc(data[4:36 + tree]) != struct.unpack_from(
            "<I", data)[0] or crc(data[36 + tree:size]) != resources_crc:
        raise ValueError("the watch face file is damaged")
    return data[8:23].split(b"\0")[0].decode(errors="replace")


def face_id(data: bytes) -> int:
    """From the content: the watch refuses an id it already has, so a changed face gets a new one."""
    return 10000 + int.from_bytes(hashlib.sha256(data).digest()[:4], "little") % (0x7FFFFFFF - 10000)


def chunk_frames(part: bytes) -> list[bytes]:
    parts = [part[i:i + CHUNK] for i in range(0, len(part), CHUNK)]
    return [HEADER.pack(HEAD, len(p) + 4, SYSTEM, len(parts), n, 0x9064) + p + struct.pack("<I", zlib.crc32(p))
            for n, p in enumerate(parts, 1)]


async def transfer(s, data: bytes, new_id: int, old_id: int = 0, timeout: float = 30.0, progress=None) -> int:
    """The result byte. `new_id` 0 with `old_id` removes that face (`data` is then only filler)."""
    send = getattr(s.gatt, "stream", None) or (lambda uuid, part: s.gatt.write(uuid, part, response=False))

    async def command(c2: int, payload: bytes) -> None:
        await send(DATA_W, frame(SYSTEM, c2, payload, s.key))

    async def reply(*wanted: int) -> tuple[int, bytes]:
        async with asyncio.timeout(timeout):
            while True:
                _, c2, body = await s.frames.get()
                if c2 in wanted:
                    try:
                        return c2, decrypt(s.key, body)
                    except ValueError:
                        return c2, body

    while not s.frames.empty():
        s.frames.get_nowait()
    await command(0x8052, b"\xa5")
    _, body = await reply(0x0052)
    if body[:1] != b"\x01":
        raise ValueError(f"the watch refused the upload ({body.hex()})")
    await command(0x9075, b"\x03" + struct.pack("<III", old_id, new_id, len(data)))
    _, body = await reply(0xA075)
    if body[:1] != b"\x01":
        raise ValueError(f"the watch refused the face ({body.hex()}): are all its face places used?")
    while True:
        c2, body = await reply(0xA064, 0xA065)
        if c2 == 0xA065:
            await command(0x9065, b"\xa5")
            return body[0] if body else -1
        offset, length = struct.unpack_from(">II", body)
        if not length or offset + length > len(data):
            raise ValueError(f"the watch asked for bytes {offset}+{length} of {len(data)}")
        for part in chunk_frames(data[offset:offset + length]):
            await send(DATA_W, part)
            await asyncio.sleep(0.001)
        if progress:
            progress(offset + length, len(data))
