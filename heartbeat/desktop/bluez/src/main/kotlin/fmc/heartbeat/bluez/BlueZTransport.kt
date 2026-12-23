// Linux: BlueZ over the system D-Bus (org.bluez: Adapter1, Device1, GattCharacteristic1). No pairing and no root:
// the watch's characteristics are open and the frames are sealed with its own secret.
package fmc.heartbeat.bluez

import fmc.heartbeat.core.FoundWatch
import fmc.heartbeat.core.Log
import fmc.heartbeat.core.WATCH_NAME
import fmc.heartbeat.core.WatchLink
import fmc.heartbeat.core.WatchTransport
import fmc.heartbeat.protocol.Uuid
import java.util.concurrent.ConcurrentHashMap
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.runInterruptible
import kotlinx.coroutines.withTimeoutOrNull
import org.bluez.Adapter1
import org.bluez.Device1
import org.bluez.GattCharacteristic1
import org.freedesktop.dbus.DBusPath
import org.freedesktop.dbus.connections.impl.DBusConnection
import org.freedesktop.dbus.connections.impl.DBusConnectionBuilder
import org.freedesktop.dbus.interfaces.ObjectManager
import org.freedesktop.dbus.interfaces.Properties
import org.freedesktop.dbus.types.Variant

private const val BUS = "org.bluez"
private const val ADAPTER = "org.bluez.Adapter1"
private const val DEVICE = "org.bluez.Device1"
private const val CHARACTERISTIC = "org.bluez.GattCharacteristic1"

private typealias Objects = Map<DBusPath, Map<String, Map<String, Variant<*>>>>

private fun Map<String, Variant<*>>.string(key: String) = get(key)?.value as? String
private fun Map<String, Variant<*>>.flag(key: String) = get(key)?.value as? Boolean ?: false

/** `busAddress`: null for the system bus; a test points this at its own bus with a fake BlueZ. */
class BlueZTransport(private val busAddress: String? = System.getenv("FMC_HEARTBEAT_DBUS")) : WatchTransport {
    private val connection: DBusConnection by lazy {
        val builder = busAddress?.let { DBusConnectionBuilder.forAddress(it) } ?: DBusConnectionBuilder.forSystemBus()
        // one signal thread: notifications are pieces of frames and must stay in order
        builder.withShared(false).receivingThreadConfig().withSignalThreadCount(1).connectionConfig().build()
    }

    private suspend fun <T> io(block: () -> T): T = runInterruptible(Dispatchers.IO, block)

    private fun objects(): Objects =
        connection.getRemoteObject(BUS, "/", ObjectManager::class.java).GetManagedObjects()

    private fun adapter(all: Objects): String =
        all.entries.firstOrNull { it.value[ADAPTER]?.flag("Powered") == true }?.key?.path
            ?: error("no powered Bluetooth adapter (is bluetoothd running and Bluetooth on?)")

    private fun watches(all: Objects): List<FoundWatch> = all.values.mapNotNull { it[DEVICE] }.mapNotNull { d ->
        val name = d.string("Name") ?: return@mapNotNull null
        val address = d.string("Address") ?: return@mapNotNull null
        if (!name.startsWith(WATCH_NAME)) return@mapNotNull null
        FoundWatch(address, name, (d["RSSI"]?.value as? Number)?.toInt())
    }

    private fun devicePath(all: Objects, address: String): String? =
        all.entries.firstOrNull { it.value[DEVICE]?.string("Address").equals(address, ignoreCase = true) }?.key?.path

    /** Discovers until `done` is true or the time is up. */
    private suspend fun discover(timeoutMs: Long, done: (Objects) -> Boolean) {
        val adapter = io { connection.getRemoteObject(BUS, adapter(objects()), Adapter1::class.java) }
        io {
            runCatching { adapter.SetDiscoveryFilter(mapOf("Transport" to Variant("le"))) }
            adapter.StartDiscovery()
        }
        try {
            withTimeoutOrNull(timeoutMs) {
                while (!done(io { objects() })) delay(500)
            }
        } finally {
            runCatching { adapter.StopDiscovery() }
        }
    }

    override suspend fun scan(timeoutMs: Long): List<FoundWatch> {
        // the whole time, so that several watches and their signal strength are seen
        var seen = emptyList<FoundWatch>()
        discover(timeoutMs) {
            seen = watches(it)
            false
        }
        return seen.sortedByDescending { it.rssi ?: Int.MIN_VALUE }
    }

    override suspend fun connect(address: String): WatchLink {
        var path = io { devicePath(objects(), address) }
        if (path == null) {
            discover(10_000) { devicePath(it, address) != null }
            path = io { devicePath(objects(), address) } ?: error("watch not found (is it near and not connected to a phone?)")
        }
        val link = BlueZLink(path)
        try {
            link.open()
        } catch (e: Throwable) {
            link.disconnect()
            throw e
        }
        return link
    }

    private inner class BlueZLink(private val path: String) : WatchLink {
        private val device = connection.getRemoteObject(BUS, path, Device1::class.java)
        private val properties = connection.getRemoteObject(BUS, path, Properties::class.java)
        /** UUID to the object path of the characteristic. */
        private val characteristics = ConcurrentHashMap<String, String>()
        private val notifying = ConcurrentHashMap<String, String>()

        @Volatile private var handler: (String, ByteArray) -> Unit = { _, _ -> }
        @Volatile private var lost = false
        private var subscription: AutoCloseable? = null

        override val isConnected: Boolean
            get() = !lost && runCatching { properties.Get<Boolean>(DEVICE, "Connected") }.getOrDefault(false)

        override fun onNotify(handler: (String, ByteArray) -> Unit) {
            this.handler = handler
        }

        suspend fun open() {
            subscription = io {
                connection.addSigHandler(Properties.PropertiesChanged::class.java) { signal ->
                    val changed = signal.propertiesChanged
                    if (signal.interfaceName == CHARACTERISTIC) {
                        val uuid = notifying[signal.path] ?: return@addSigHandler
                        val value = changed["Value"]?.value ?: return@addSigHandler
                        bytes(value)?.let { handler(uuid, it) }
                    } else if (signal.interfaceName == DEVICE && signal.path == path) {
                        if (changed["Connected"]?.value == false) lost = true
                    }
                }
            }
            io { device.Connect() }
            while (!io { properties.Get<Boolean>(DEVICE, "ServicesResolved") }) delay(100)
            for ((objectPath, interfaces) in io { objects() }) {
                if (!objectPath.path.startsWith("$path/")) continue
                val uuid = interfaces[CHARACTERISTIC]?.string("UUID") ?: continue
                characteristics[uuid.lowercase()] = objectPath.path
            }
            for (uuid in listOf(Uuid.SHELL_NOTIFY, Uuid.CMD_NOTIFY, Uuid.DATA_NOTIFY)) {
                val objectPath = characteristics[uuid] ?: error("the device lacks characteristic $uuid: not this watch?")
                notifying[objectPath] = uuid
                io { characteristic(objectPath).StartNotify() }
            }
            Log.debug("subscribed")
        }

        private fun bytes(value: Any): ByteArray? = when (value) {
            is ByteArray -> value
            is List<*> -> ByteArray(value.size) { (value[it] as Number).toByte() }
            else -> null
        }

        private fun characteristic(objectPath: String) =
            connection.getRemoteObject(BUS, objectPath, GattCharacteristic1::class.java)

        override suspend fun write(uuid: String, data: ByteArray) {
            val objectPath = characteristics[uuid] ?: error("unknown characteristic $uuid")
            // "request" is a write with response; BlueZ does the long write when the frame exceeds the MTU
            io { characteristic(objectPath).WriteValue(data, mapOf("type" to Variant("request"))) }
        }

        override suspend fun disconnect() {
            lost = true
            runCatching { subscription?.close() }
            runCatching { io { device.Disconnect() } }
        }
    }
}
