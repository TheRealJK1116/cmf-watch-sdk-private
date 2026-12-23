"""A BlueZ and a CMF Watch Pro 2 with the fmc-heartbeat app, on a private D-Bus. The watch side uses the frames of the
reference host (src/wp2apps/link.py), so the Kotlin port is checked against it. It is a model, not the hardware."""

import asyncio
import struct

from dbus_fast import PropertyAccess, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.service import ServiceInterface, dbus_method, dbus_property

from wp2apps import link

KEY = bytes(range(16))
ADDRESS = "AA:BB:CC:DD:EE:FF"
ADAPTER_PATH = "/org/bluez/hci0"
DEVICE_PATH = ADAPTER_PATH + "/dev_" + ADDRESS.replace(":", "_")
MTU_NOTIFY = 20


class Watch:
    def __init__(self):
        self.parser = link.Parser()
        self.chars = {}
        self.connected = False
        self.epoch = 0
        self.lease_until = 0.0
        self.seq = 0
        self.leases = 0
        self.stops = 0
        self.connects = 0
        self.bpm = 82

    def notify(self, uuid, data):
        char = self.chars[uuid]
        if not (self.connected and char.notifying):
            return
        for i in range(0, len(data), MTU_NOTIFY):
            char.value = data[i:i + MTU_NOTIFY]
            char.emit_properties_changed({"Value": char.value})

    def reply(self, c2, payload):
        self.notify(link.CMD_N, link.frame(link.SYSTEM, c2, payload, KEY))

    def write(self, uuid, data):
        if uuid == link.SHELL_W:
            if data == b"AT GETSECRET\r\n":
                self.notify(link.SHELL_N, f"GETSECRET:{KEY.hex()},OK".encode())
            return
        for c1, c2, body in self.parser.feed(data):
            if c1 != link.SYSTEM:
                continue
            plain = link.decrypt(KEY, body)
            if c2 == 0x90A7:  # PING: status, running slot, flags
                self.reply(0xB0A7, bytes([0, 0, 1]))
            elif c2 == 0x90A5:  # MSG: slot, HB1
                self.message(plain[1:])
                self.reply(0xB0A5, b"\0")

    def message(self, m):
        assert m[:2] == b"H\x01", m
        epoch = struct.unpack_from("<I", m, 3)[0]
        if m[2] == 1:
            self.leases += 1
            self.epoch = epoch
            self.lease_until = asyncio.get_running_loop().time() + m[7]
        elif m[2] == 2 and epoch == self.epoch:
            self.stops += 1
            self.lease_until = 0.0

    async def run(self):
        loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(0.5)
            if loop.time() < self.lease_until:
                report = struct.pack("<2sBIHIBBBBB", b"H\x01", 0x81, self.epoch, self.seq & 0xFFFF,
                                     int(loop.time() * 1000) & 0xFFFFFFFF, 1, 1, self.bpm, 64, 0)
                self.reply(link.STUB_EVENT, bytes([self.seq & 0xFF, 0]) + report)
                self.seq += 1


class Adapter(ServiceInterface):
    def __init__(self):
        super().__init__("org.bluez.Adapter1")

    @dbus_property(access=PropertyAccess.READ)
    def Powered(self) -> "b":
        return True

    @dbus_method()
    def SetDiscoveryFilter(self, filter: "a{sv}"):
        pass

    @dbus_method()
    def StartDiscovery(self):
        pass

    @dbus_method()
    def StopDiscovery(self):
        pass


class Device(ServiceInterface):
    def __init__(self, watch):
        super().__init__("org.bluez.Device1")
        self.watch = watch

    @dbus_property(access=PropertyAccess.READ)
    def Address(self) -> "s":
        return ADDRESS

    @dbus_property(access=PropertyAccess.READ)
    def Name(self) -> "s":
        return "CMF Watch Pro 2"

    @dbus_property(access=PropertyAccess.READ)
    def RSSI(self) -> "n":
        return -55

    @dbus_property(access=PropertyAccess.READ)
    def Connected(self) -> "b":
        return self.watch.connected

    @dbus_property(access=PropertyAccess.READ)
    def ServicesResolved(self) -> "b":
        return self.watch.connected

    def set(self, connected):
        self.watch.connected = connected
        if not connected:
            for char in self.watch.chars.values():
                char.notifying = False
            self.watch.lease_until = 0.0
        self.emit_properties_changed({"Connected": connected, "ServicesResolved": connected})

    @dbus_method()
    def Connect(self):
        self.watch.connects += 1
        self.set(True)

    @dbus_method()
    def Disconnect(self):
        self.set(False)


class Characteristic(ServiceInterface):
    def __init__(self, watch, uuid):
        super().__init__("org.bluez.GattCharacteristic1")
        self.watch, self.uuid = watch, uuid
        self.value = b""
        self.notifying = False

    @dbus_property(access=PropertyAccess.READ)
    def UUID(self) -> "s":
        return self.uuid

    @dbus_property(access=PropertyAccess.READ)
    def Value(self) -> "ay":
        return self.value

    @dbus_method()
    def WriteValue(self, value: "ay", options: "a{sv}"):
        assert options.get("type") == Variant("s", "request"), options
        self.watch.write(self.uuid, bytes(value))

    @dbus_method()
    def StartNotify(self):
        self.notifying = True

    @dbus_method()
    def StopNotify(self):
        self.notifying = False


async def serve(bus_address):
    bus = await MessageBus(bus_address=bus_address).connect()
    watch = Watch()
    device = Device(watch)
    bus.export(ADAPTER_PATH, Adapter())
    bus.export(DEVICE_PATH, device)
    for i, uuid in enumerate((link.SHELL_W, link.SHELL_N, link.CMD_W, link.CMD_N, link.DATA_N)):
        watch.chars[uuid] = Characteristic(watch, uuid)
        bus.export(f"{DEVICE_PATH}/service0001/char{i:04x}", watch.chars[uuid])
    await bus.request_name("org.bluez")
    return bus, watch, device
