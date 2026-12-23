package fmc.heartbeat.core

import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout

private val FAST = Timing(
    pingMs = 20, leaseEveryMs = 100, noReportMs = 600, scanMs = 100, connectMs = 1000, replyMs = 200,
    backoffMs = 20, backoffMaxMs = 80,
)

class ServiceTest {
    private fun run(body: suspend (FakeWatch, HeartbeatService) -> Unit) = runBlocking {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        val watch = FakeWatch()
        val service = HeartbeatService(watch, scope, staleMs = 400, timing = FAST)
        try {
            service.start()
            body(watch, service)
        } finally {
            service.stop()
            scope.cancel()
        }
    }

    private suspend fun until(what: () -> Boolean) = withTimeout(5_000) { while (!what()) delay(5) }

    private fun HeartbeatService.bpm() = snapshot.value.current(now(), staleMs)

    private suspend fun leased(watch: FakeWatch, service: HeartbeatService) =
        until { watch.epoch != 0L && service.snapshot.value.connected }

    @Test fun readingsArriveAndGoStale() = run { watch, service ->
        leased(watch, service)
        watch.report(bpm = 82, watchMs = 1000)
        until { service.bpm() == 82 }
        assertEquals(77, service.snapshot.value.battery)
        assertEquals(listOf(82), service.history.since(0).map { it.bpm })
        delay(500)
        assertNull(service.bpm(), "an old reading is not current")
        assertTrue(service.snapshot.value.sampleTime != null, "but we know when it was")
    }

    @Test fun missingReadingIsNeverZero() = run { watch, service ->
        leased(watch, service)
        watch.report(bpm = 0, watchMs = 1000)
        until { service.snapshot.value.sensor == SensorState.MEASURING }
        assertNull(service.bpm())
        watch.report(bpm = 0, worn = false, watchMs = 2000)
        until { service.snapshot.value.sensor == SensorState.OFF_WRIST }
        watch.report(bpm = 0, state = 5, watchMs = 3000)
        until { service.snapshot.value.sensor == SensorState.WAKE_SCREEN }
        assertTrue(service.history.since(0).isEmpty())
    }

    @Test fun reconnectsAndDropsWhatWasQueuedBefore() = run { watch, service ->
        leased(watch, service)
        watch.report(bpm = 90, watchMs = 1000)
        until { service.bpm() == 90 }
        val old = watch.epoch
        watch.refuseConnect = true
        watch.drop()
        until { service.snapshot.value.link == LinkState.RECONNECTING }
        assertNull(service.bpm(), "nothing is current without a link")
        watch.refuseConnect = false
        until { watch.connections == 2 && watch.epoch != old && service.snapshot.value.connected }
        watch.report(bpm = 111, watchMs = 2000, forEpoch = old)
        delay(100)
        assertNull(service.bpm(), "a message queued for the old connection is ignored")
        watch.report(bpm = 70, watchMs = 9000)
        until { service.bpm() == 70 }
    }

    @Test fun silentWatchAndClosedApp() = run { watch, service ->
        leased(watch, service)
        until { service.snapshot.value.sensor == SensorState.NO_REPORTS }
        watch.appRunning = false
        until { service.snapshot.value.sensor == SensorState.NO_APP }
        watch.epoch = 0
        watch.appRunning = true
        until { watch.epoch != 0L }
        watch.silent = true
        until { service.snapshot.value.link == LinkState.RECONNECTING }
    }

    @Test fun stopTellsTheWatch() = run { watch, service ->
        leased(watch, service)
        service.stop()
        assertEquals(1, watch.stops)
        assertEquals(false, watch.current!!.alive)
        assertEquals(LinkState.STOPPED, service.snapshot.value.link)
    }

    @Test fun aQueuedReportKeepsItsTime() {
        val clock = WatchClock()
        assertEquals(10_000, clock.toLocal(watchMs = 5_000, received = 10_000))
        // made one second later, delivered nine seconds late
        assertEquals(11_000, clock.toLocal(watchMs = 6_000, received = 20_000))
        val wrap = WatchClock()
        wrap.toLocal(0xFFFF_FFFFL - 499, 50_000)
        assertEquals(51_000, wrap.toLocal(500, 51_000))
    }

    @Test fun configRoundTripAndBadValues() {
        val file = Files.createTempFile("heartbeat", ".properties")
        val config = Config(port = 9000, allowedHosts = listOf("a.example"), staleSeconds = 9, logLevel = Level.DEBUG)
        config.save(file)
        assertEquals(config, Config.load(file))
        Files.writeString(file, "port=abc\nstaleSeconds=0\n")
        assertEquals(Config(), Config.load(file))
        Files.delete(file)
    }
}
