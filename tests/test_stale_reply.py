import asyncio
import struct
import unittest

from wp2apps import install, link, package

KEY = bytes(range(16))
LOADER = package.pack(bytes(64), name="loader", version=1, kind=package.KIND_LOADER, model="wp2")
APP = package.pack(bytes(300), name="hello", version=1, kind=package.KIND_APP, model="wp2")


class Watch:
    """A stub 32 whose every reply is notified twice, the second copy a little later."""

    def __init__(self):
        self.session = link.Session()
        self.session.gatt, self.session.key = self, KEY
        self.begun = []

    async def write(self, uuid, data, response=True):
        (_, c2, body), = link.Parser().feed(data)
        payload = link.decrypt(KEY, body)
        reply = b"\0"
        if c2 == install.INFO:
            if payload[0] == install.STUB_SLOT:
                reply += struct.pack("<IB", 32, 3)
            elif payload[0] == install.LOADER_SLOT:
                reply += LOADER[:package.HEADER_SIZE]
            elif payload[0] == install.SHELL_SLOT:
                reply = bytes([install.Status.BAD_REQUEST])
        elif c2 == install.BEGIN:
            self.begun.append(payload[0])
        elif c2 == install.DATA:
            reply += struct.pack("<I", struct.unpack_from("<I", payload)[0] + len(payload) - 4)
        frame = (link.SYSTEM, c2 | 0xA000, link.encrypt(KEY, reply))
        loop = asyncio.get_running_loop()
        loop.call_later(0.01, self.session._route, frame)
        loop.call_later(0.04, self.session._route, frame)


class StaleReplyTest(unittest.IsolatedAsyncioTestCase):
    async def test_install_survives_repeated_replies(self):
        watch = Watch()
        # what the handshake ends with: its second copy is still on the way when the install starts
        await watch.session.request(link.SYSTEM, install.INFO, b"\xff", install.INFO | 0xA000)
        self.assertEqual(await install.install(watch.session, APP), 0)
        self.assertEqual(watch.begun, [0])


if __name__ == "__main__":
    unittest.main()
