"""Read-only: what the watch answers to the queries `wp2apps install` starts with. Writes nothing to the watch.

uv run --locked python heartbeat/diag_info.py AA:BB:CC:DD:EE:FF

It binds like `wp2apps list` does, so the watch may show "Paired". Prints status bytes, not package contents."""

import asyncio
import sys

from wp2apps import blegatt, install, link

QUERIES = (("stub version", install.STUB_SLOT), ("figOS shell", install.SHELL_SLOT), ("slot 0", 0),
           ("slot 1", 1), ("loader", install.LOADER_SLOT))


def drain(queue):
    count = 0
    while not queue.empty():
        queue.get_nowait()
        count += 1
    return count


def describe(slot, reply):
    status = install.Status(reply[0]).name if reply and reply[0] in iter(install.Status) else repr(reply[:1])
    text = f"{status}, {len(reply)} bytes"
    if slot == install.STUB_SLOT and len(reply) >= 6 and reply[0] == 0:
        text += f", stub {int.from_bytes(reply[1:5], 'little')}, abi_minor {reply[5]}"
    return text


async def main(address):
    async with blegatt.gatt_over_ble(address) as gatt:
        session = link.Session()
        await session.handshake(gatt)
        for label, slot in QUERIES:
            left = drain(session.frames)
            try:
                reply = await session.request(link.SYSTEM, install.INFO, bytes([slot]), install.INFO | 0xA000)
                answer = describe(slot, reply)
            except TimeoutError:
                answer = "no answer"
            await asyncio.sleep(1)
            extra = drain(session.frames)
            print(f"{label:13} {answer}  (stray frames before: {left}, after: {extra})")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1]))
