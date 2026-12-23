// The parts put together: watch (or demo) source and server, started and stopped by the window or the command line.
package fmc.heartbeat.app

import fmc.heartbeat.bluez.BlueZTransport
import fmc.heartbeat.core.Config
import fmc.heartbeat.core.DemoSource
import fmc.heartbeat.core.HeartSource
import fmc.heartbeat.core.HeartbeatService
import fmc.heartbeat.core.Log
import fmc.heartbeat.core.WatchTransport
import fmc.heartbeat.server.Server
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.withTimeoutOrNull

class Companion(initial: Config, val demo: Boolean, val transport: WatchTransport = BlueZTransport()) {
    val config = MutableStateFlow(initial)
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private val service =
        if (demo) null
        else HeartbeatService(
            transport, scope, initial.address, initial.staleSeconds * 1000L, initial.historyMinutes * 60_000L,
        )
    val source: HeartSource = service ?: DemoSource(scope, initial.staleSeconds * 1000L)

    /** null while not serving. */
    val server = MutableStateFlow<Server?>(null)
    val serverError = MutableStateFlow<String?>(null)

    fun connect(address: String? = null) {
        if (address != null) {
            service?.address = address
            save(config.value.copy(address = address))
        }
        service?.start()
    }

    suspend fun disconnect() {
        service?.stop()
    }

    fun serve() {
        if (server.value != null) return
        val c = config.value
        val s = Server(source, c.bind, c.port, c.allowedHosts)
        try {
            s.start()
            server.value = s
            serverError.value = null
        } catch (e: java.io.IOException) {
            serverError.value = "cannot listen on ${c.bind}:${c.port}: ${e.message}"
            Log.warn(serverError.value!!)
        }
    }

    fun stopServing() {
        server.value?.stop()
        server.value = null
    }

    /** Settings take effect for the server at once, for the rest at the next start. */
    fun save(new: Config) {
        val old = config.value
        config.value = new
        Log.level = new.logLevel
        runCatching { new.save() }.onFailure { Log.warn("settings not saved: ${it.message}") }
        if (server.value != null && (old.bind != new.bind || old.port != new.port || old.allowedHosts != new.allowedHosts)) {
            stopServing()
            serve()
        }
    }

    suspend fun shutdown() {
        // the watch is told to stop its sensor before we go
        withTimeoutOrNull(5_000) { disconnect() }
        stopServing()
        scope.cancel()
    }
}
