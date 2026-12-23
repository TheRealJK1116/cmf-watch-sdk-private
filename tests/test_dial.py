"""Watch face upload against a fake watch, and the committed face file."""

import asyncio
import struct
import zlib
from pathlib import Path

import pytest

from wp2apps import dial, link

FACE = Path(__file__).parents[1] / "watchface" / "dial.bin"
KEY = bytes(range(16))


class Watch:
    """Pulls the file in two requests, then answers the result."""

    def __init__(self, session, size, result=1):
        self.s, self.size, self.result, self.got, self.asked = session, size, result, bytearray(), []
        self.asks = [(0, size // 2), (size // 2, size - size // 2)]

    async def write(self, uuid, data, response=True):
        assert uuid == dial.DATA_W and not response
        _, length, _, count, index, c2 = link.HEADER.unpack_from(data)
        body = data[link.HEADER.size:]
        assert len(body) == length
        if c2 == 0x9064:
            assert struct.unpack("<I", body[-4:])[0] == zlib.crc32(body[:-4])
            self.got += body[:-4]
            if index == count:
                self.ask()
            return
        self.asked.append((c2, link.decrypt(KEY, body)))
        if c2 == 0x8052:
            self.answer(0x0052, b"\x01")
        elif c2 == 0x9075:
            self.answer(0xA075, b"\x01")
            self.ask()

    def ask(self):
        if self.asks:
            self.answer(0xA064, struct.pack(">IIB", *self.asks.pop(0), 0))
        else:
            self.answer(0xA065, bytes([self.result]))

    def answer(self, c2, payload):
        self.s.frames.put_nowait((link.SYSTEM, c2, link.encrypt(KEY, payload)))


def test_upload_sends_the_whole_file():
    data = FACE.read_bytes()

    async def run():
        s = link.Session()
        s.key = KEY
        s.gatt = watch = Watch(s, len(data))
        return await dial.transfer(s, data, dial.face_id(data), timeout=2), watch

    result, watch = asyncio.run(run())
    assert result == dial.OK and bytes(watch.got) == data
    assert watch.asked[1] == (0x9075, b"\x03" + struct.pack("<III", 0, dial.face_id(data), len(data)))
    assert watch.asked[-1] == (0x9065, b"\xa5")


def test_the_committed_face_is_intact():
    data = FACE.read_bytes()
    assert dial.face_name(data) == "Ember"
    for bad in (data[:-1], data[:100] + bytes([data[100] ^ 1]) + data[101:]):
        with pytest.raises(ValueError):
            dial.face_name(bad)


def test_the_committed_contour_face_is_intact():
    assert dial.face_name(FACE.with_name("contour.bin").read_bytes()) == "Contour"


class Listed(Watch):
    """A watch with a full list: answers the list, deletes, and refuses an append while six are listed."""

    def __init__(self, session, size):
        super().__init__(session, size)
        self.ids, self.pending = [273, 274, 275, 276, 277, 280], None

    async def write(self, uuid, data, response=True):
        c2 = link.HEADER.unpack_from(data)[5]
        if c2 == 0x9055:
            body = bytes([1, 0, len(self.ids), 7]) + struct.pack(f"<{len(self.ids)}I", *self.ids)
            return self.answer(0xA055, body)
        if c2 == 0x9075:
            _, old, new, size = struct.unpack("<BIII", link.decrypt(KEY, data[link.HEADER.size:]))
            if not new:
                self.ids.remove(old)
            self.result = 0x0A if new and len(self.ids) >= 6 else 1
            if self.result == 1 and new:
                self.ids.append(new)
            self.got, self.asks = bytearray(), [(0, size)]
        await super().write(uuid, data, response)


def test_a_full_watch_needs_a_face_to_replace():
    data = FACE.read_bytes()

    async def run():
        s = link.Session()
        s.key = KEY
        s.gatt = watch = Listed(s, len(data))
        with pytest.raises(ValueError, match="6 faces on the watch"):
            await dial.install(s, data)
        assert await dial.install(s, data, replace=274) == dial.face_id(data)
        return watch.ids

    assert asyncio.run(run()) == [273, 275, 276, 277, 280, dial.face_id(data)]


class Twice(Watch):
    """As the real watch does (2026-12-23 trace): every reply arrives twice, once per notify characteristic."""

    def answer(self, c2, payload):
        super().answer(c2, payload)
        super().answer(c2, payload)


def test_a_reply_that_arrives_twice_is_answered_once():
    data = FACE.read_bytes()

    async def run():
        s = link.Session()
        s.key = KEY
        s.gatt = watch = Twice(s, len(data))
        return await dial.transfer(s, data, dial.face_id(data), timeout=2), watch

    result, watch = asyncio.run(run())
    assert result == dial.OK and bytes(watch.got) == data
