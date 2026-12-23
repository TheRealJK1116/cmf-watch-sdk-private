"""Installs a stock watch face (.bin) over the stock protocol, on the session `install` already uses.

Protocol: cmf-watch-utils (`wf-flash`), reverse-engineered. init1 `0x8052`, init2 `0x9075` (old id, new id, size), then
the watch pulls the file (`0xA064` offset, length -> `0x9064` frames, in the clear) and ends with `0xA065` and a result
byte. Everything goes to the data characteristic."""

import asyncio
import hashlib
import struct
import zlib

from .link import CMD_W, HEAD, HEADER, SYSTEM, decrypt, frame

DATA_W = "02f00000-0000-0000-0000-00000000ffe1"
CHUNK = 160  # file bytes per frame, as cmf-watch-utils sends them
OK, NOT_ACTIVATED = 1, 0x0A
BUILT_IN = frozenset({273, 274, 275, 276, 277, 280})  # docs/recon.md, "Stock watch faces"
PHOTO = 0xFFFFFFFF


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


async def faces(s, timeout: float = 6.0) -> tuple[int, list[int]]:
    """(index of the active face, ids in the watch's list), by the stock "get" (`0x9055 00`)."""
    while not s.frames.empty():
        s.frames.get_nowait()
    await s.gatt.write(CMD_W, frame(SYSTEM, 0x9055, b"\x00", s.key), response=False)
    async with asyncio.timeout(timeout):
        while True:
            _, c2, body = await s.frames.get()
            if c2 != 0xA055:
                continue
            try:
                body = decrypt(s.key, body)
            except ValueError:
                continue
            if len(body) >= 4:  # 01, active, count, 07, count x u32
                return body[1], [struct.unpack_from("<I", body, at)[0] for at in range(4, len(body) - 3, 4)]


def describe(listed: tuple[int, list[int]]) -> str:
    active, ids = listed
    kind = lambda i: "built in" if i in BUILT_IN else "photo" if i == PHOTO else "added"
    return "\n".join([f"{len(ids)} faces on the watch:"] + [
        f"  {n + 1}. id {i} ({kind(i)}){' - showing now' if n == active else ''}" for n, i in enumerate(ids)])


async def install(s, data: bytes, replace: int = 0, progress=None, log=None) -> int:
    """Adds the face and returns its id. `replace`: a listed face to delete first (deleting and then adding is what
    works on hardware, cmf-watch-utils; overwriting in one go did not always)."""
    new = face_id(data)
    if replace:
        if replace not in (await faces(s))[1]:
            raise ValueError(f"the watch has no face with id {replace} (see --list)")
        result = await transfer(s, data, 0, replace, progress=progress, log=log)
        if result != OK:
            raise ValueError(f"the watch did not remove face {replace} (answer {result:#x})")
    result = await transfer(s, data, new, progress=progress, log=log)
    if result == OK:
        return new
    if result != NOT_ACTIVATED:
        raise ValueError(f"the watch answered {result:#x}")
    listed = await faces(s)
    raise ValueError(f"the watch took the file but did not add the face.\n{describe(listed)}\n"
                     + ("Six is the most it takes, built-in ones included: run again with --replace <id> of one you "
                        "can spare." if len(listed[1]) >= 6 else "The list is not full. The answer (0x0a) does not "
                        "say why: restart the watch and try again."))


async def transfer(s, data: bytes, new_id: int, old_id: int = 0, timeout: float = 30.0, progress=None, log=None) -> int:
    """The result byte. `new_id` 0 with `old_id` removes that face (`data` is then only filler). `log` gets a line
    for everything sent and answered."""
    log = log or (lambda line: None)
    send = getattr(s.gatt, "stream", None) or (lambda uuid, part: s.gatt.write(uuid, part, response=False))

    async def command(c2: int, payload: bytes) -> None:
        log(f"sent {c2:#06x} {payload.hex()}")
        await send(DATA_W, frame(SYSTEM, c2, payload, s.key))

    async def reply(*wanted: int) -> tuple[int, bytes]:
        async with asyncio.timeout(timeout):
            while True:
                _, c2, body = await s.frames.get()
                try:
                    body = decrypt(s.key, body)
                except ValueError:
                    pass
                log(f"got  {c2:#06x} {body.hex()}")
                if c2 in wanted:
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
    # The watch sends each reply on both notify characteristics. Answering a chunk request twice corrupts the file (the
    # watch takes the repeat for the next part), so a repeat that is already waiting when a chunk has gone out is
    # dropped. The watch's own retry of a lost chunk comes seconds later and is answered.
    clock, sent_request, sent_at = asyncio.get_running_loop().time, None, 0.0
    while True:
        c2, body = await reply(0xA064, 0xA065)
        if c2 == 0xA065:
            await command(0x9065, b"\xa5")
            return body[0] if body else -1
        offset, length = struct.unpack_from(">II", body)
        if not length or offset + length > len(data):
            raise ValueError(f"the watch asked for bytes {offset}+{length} of {len(data)}")
        if (offset, length) == sent_request and clock() - sent_at < 1.0:
            continue
        for part in chunk_frames(data[offset:offset + length]):
            await send(DATA_W, part)
            await asyncio.sleep(0.001)
        sent_request, sent_at = (offset, length), clock()
        if progress:
            progress(offset + length, len(data))
