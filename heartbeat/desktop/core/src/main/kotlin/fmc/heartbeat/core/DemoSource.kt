// Made-up readings to set up OBS without the watch. Everything it produces is marked as demo.
package fmc.heartbeat.core

import kotlin.math.sin
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

class DemoSource(scope: CoroutineScope, override val staleMs: Long = 5_000) : HeartSource {
    private val state = MutableStateFlow(Snapshot(demo = true))
    override val snapshot: StateFlow<Snapshot> get() = state
    override val history = History(30 * 60_000)
    override fun now() = System.currentTimeMillis()

    init {
        fun value(t: Long) = (78 + 9 * sin(t / 19_000.0) + 3 * sin(t / 3_700.0)).toInt()
        val start = now()
        for (s in 180 downTo 1) history.add(Sample(start - s * 1000L, value(start - s * 1000L)))
        scope.launch {
            while (true) {
                val t = now()
                history.add(Sample(t, value(t)))
                state.value = Snapshot(LinkState.CONNECTED, SensorState.MEASURING, "demo", value(t), t, demo = true)
                delay(1000)
            }
        }
    }
}
