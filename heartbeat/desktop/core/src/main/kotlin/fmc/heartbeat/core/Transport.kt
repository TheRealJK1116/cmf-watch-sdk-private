// What an operating system has to provide. BlueZ implements it for Linux (module bluez).
package fmc.heartbeat.core

import fmc.heartbeat.protocol.Link

data class FoundWatch(val address: String, val name: String, val rssi: Int?)

interface WatchLink : Link {
    val isConnected: Boolean

    suspend fun disconnect()
}

interface WatchTransport {
    /** Watches that advertise or are already known to the system. */
    suspend fun scan(timeoutMs: Long): List<FoundWatch>

    /** Connects and subscribes to the three notify characteristics. */
    suspend fun connect(address: String): WatchLink
}

const val WATCH_NAME = "CMF Watch Pro 2"
