// Keeps the watch connected and turns its reports into snapshots.
package fmc.heartbeat.core

import fmc.heartbeat.protocol.Heartbeat
import fmc.heartbeat.protocol.Report
import fmc.heartbeat.protocol.SendResult
import fmc.heartbeat.protocol.Session
import fmc.heartbeat.protocol.WatchState
import java.security.SecureRandom
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import kotlinx.coroutines.withTimeoutOrNull

data class Timing(
    val pingMs: Long = 1_000,
    val leaseEveryMs: Long = 5_000,
    val leaseSeconds: Int = 20,
    /** Longer than two lease periods: an app with nothing to measure reports only when a lease arrives. */
    val noReportMs: Long = 12_000,
    val scanMs: Long = 8_000,
    val connectMs: Long = 30_000,
    val replyMs: Long = 6_000,
    val backoffMs: Long = 1_000,
    val backoffMaxMs: Long = 30_000,
)

class HeartbeatService(
    private val transport: WatchTransport,
    private val scope: CoroutineScope,
    @Volatile var address: String = "",
    override val staleMs: Long = 5_000,
    historyMs: Long = 30 * 60_000,
    private val timing: Timing = Timing(),
    private val clock: () -> Long = System::currentTimeMillis,
) : HeartSource {
    private val state = MutableStateFlow(Snapshot())
    override val snapshot: StateFlow<Snapshot> get() = state
    override val history = History(historyMs)
    override fun now() = clock()

    private var job: Job? = null

    @Synchronized
    fun start() {
        if (job?.isActive == true) return
        job = scope.launch { supervise() }
    }

    /** Tells the watch to stop the sensor, then disconnects. */
    suspend fun stop() {
        val running = synchronized(this) { job.also { job = null } }
        running?.cancelAndJoin()
        state.value = Snapshot()
    }

    private suspend fun supervise() {
        var backoff = timing.backoffMs
        var lostBefore = false
        while (true) {
            var connected = false
            try {
                run(lostBefore) {
                    connected = true
                    backoff = timing.backoffMs
                }
            } catch (e: CancellationException) {
                // a timeout of the transport is a failure like any other; a stop() is not
                if (e !is kotlinx.coroutines.TimeoutCancellationException) throw e
                fail("timed out")
            } catch (e: Exception) {
                fail(e.message ?: e.javaClass.simpleName)
            }
            lostBefore = lostBefore || connected
            delay(backoff)
            backoff = minOf(backoff * 2, timing.backoffMaxMs)
        }
    }

    private fun fail(why: String) {
        Log.warn("link: $why")
        // the reading goes: nothing of the old link is current
        state.update {
            Snapshot(link = LinkState.RECONNECTING, watch = it.watch, sampleTime = it.sampleTime, lost = it.lost, error = why)
        }
    }

    private suspend fun run(reconnect: Boolean, onConnected: () -> Unit) {
        val busy = if (reconnect) LinkState.RECONNECTING else null
        var target = address
        if (target.isEmpty()) {
            state.update { it.copy(link = busy ?: LinkState.SCANNING) }
            target = transport.scan(timing.scanMs).maxByOrNull { it.rssi ?: Int.MIN_VALUE }?.address
                ?: error("no watch found: is it near, and is the phone's Bluetooth off?")
        }
        state.update { it.copy(link = busy ?: LinkState.CONNECTING) }
        Log.info("connecting to ${Log.redact(target)}")
        val link = withTimeout(timing.connectMs) { transport.connect(target) }
        var session: Session? = null
        val epoch = SecureRandom().nextInt().toLong() and 0xFFFF_FFFFL
        try {
            val s = Session.open(link, timing.replyMs)
            session = s
            onConnected()
            Log.info("connected")
            state.update {
                it.copy(link = LinkState.CONNECTED, sensor = SensorState.STARTING, watch = target, error = null, rttMs = null)
            }
            stream(link, s, epoch)
        } finally {
            withContext(NonCancellable) {
                // tell the watch only when we are leaving on purpose and can still reach it
                if (link.isConnected) {
                    session?.let { s -> withTimeoutOrNull(2_000) { runCatching { s.send(Heartbeat.stop(epoch)) } } }
                }
                runCatching { link.disconnect() }
            }
        }
    }

    private suspend fun stream(link: WatchLink, session: Session, epoch: Long): Unit = coroutineScope {
        val clockMap = WatchClock()
        var lastReport = clock()
        var lastSeq = -1
        launch {
            for (event in session.events) {
                val report = Heartbeat.parse(event.data) ?: continue
                if (lastSeq >= 0) {
                    val gap = (event.seq - lastSeq - 1) and 0xFF
                    if (gap in 1..127) state.update { it.copy(lost = it.lost + gap) }
                }
                lastSeq = event.seq
                // queued before this connection
                if (report.epoch != epoch) continue
                val now = clock()
                lastReport = now
                apply(report, clockMap.toLocal(report.watchMs, now))
            }
        }
        var leasedAt = Long.MIN_VALUE / 2
        while (true) {
            if (!link.isConnected) error("the watch disconnected")
            val before = System.nanoTime()
            val ping = session.ping()
            val rtt = (System.nanoTime() - before) / 1_000_000
            state.update { it.copy(rttMs = rtt) }
            val now = clock()
            var problem: SensorState? = when {
                !ping.appRunning -> SensorState.NO_APP
                ping.paused -> SensorState.PAUSED
                else -> null
            }
            // an app that was just opened gets its lease at once
            val reopened = problem == null && state.value.sensor == SensorState.NO_APP
            if (problem == null && (reopened || now - leasedAt >= timing.leaseEveryMs)) {
                when (session.send(Heartbeat.lease(epoch, timing.leaseSeconds))) {
                    SendResult.OK -> {
                        leasedAt = now
                        if (reopened) {
                            lastReport = now
                            state.update { it.copy(sensor = SensorState.STARTING) }
                        }
                    }
                    SendResult.NO_APP -> problem = SensorState.NO_APP
                    SendResult.PAUSED -> problem = SensorState.PAUSED
                    // tried again with the next ping
                    SendResult.FULL, SendResult.REFUSED -> Unit
                }
            }
            if (problem == null && now - lastReport > timing.noReportMs) problem = SensorState.NO_REPORTS
            problem?.let { p -> state.update { it.copy(sensor = p, bpm = null) } }
            delay(timing.pingMs)
        }
    }

    private fun apply(r: Report, time: Long) {
        val sensor = when (r.state) {
            WatchState.IDLE -> SensorState.IDLE
            WatchState.MEASURING -> if (r.worn || r.bpm != null) SensorState.MEASURING else SensorState.OFF_WRIST
            WatchState.UNSUPPORTED -> SensorState.UNSUPPORTED
            WatchState.STOPPED -> SensorState.STOPPED
            WatchState.CLOSING -> SensorState.CLOSED
            WatchState.WAKE_SCREEN -> SensorState.WAKE_SCREEN
        }
        state.update {
            it.copy(sensor = sensor, bpm = r.bpm, battery = r.battery, sampleTime = if (r.bpm != null) time else it.sampleTime)
        }
        if (r.bpm != null) history.add(Sample(time, r.bpm!!))
    }
}

/**
 * The watch's millisecond clock mapped to ours by the smallest delivery delay seen, so that a report which waited in
 * a queue keeps the time it was made.
 */
class WatchClock {
    private var first: Long? = null
    private var offset = Long.MAX_VALUE

    fun toLocal(watchMs: Long, received: Long): Long {
        val base = first ?: watchMs.also { first = it }
        // signed difference of two u32: right across a wrap
        val since = (watchMs - base).toInt().toLong()
        offset = minOf(offset, received - since)
        return offset + since
    }
}
