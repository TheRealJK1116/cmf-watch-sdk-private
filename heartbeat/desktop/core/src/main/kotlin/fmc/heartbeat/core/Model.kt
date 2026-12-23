// The state the server and the window show, and the rules for when a reading counts as current.
package fmc.heartbeat.core

enum class LinkState { STOPPED, SCANNING, CONNECTING, CONNECTED, RECONNECTING }

enum class SensorState(val hint: String) {
    UNKNOWN("Not connected"),
    STARTING("Waiting for the watch app"),
    NO_APP("Open fmc-heartbeat on the watch"),
    PAUSED("Paused by the watch (screen off, call or notification)"),
    NO_REPORTS("No data from the app: is fmc-heartbeat the open app, and was the watch paired once?"),
    IDLE("The watch app is idle"),
    MEASURING("Measuring"),
    OFF_WRIST("Watch not on the wrist"),
    WAKE_SCREEN("Wake the watch screen to start the sensor"),
    STOPPED("Sharing is switched off on the watch"),
    CLOSED("The watch app was closed"),
    UNSUPPORTED("The App Loader on the watch is too old for heart rate"),
}

data class Snapshot(
    val link: LinkState = LinkState.STOPPED,
    val sensor: SensorState = SensorState.UNKNOWN,
    val watch: String? = null,
    val bpm: Int? = null,
    /** When the latest valid reading was taken (computer's clock, ms). Kept after it goes stale. */
    val sampleTime: Long? = null,
    val battery: Int? = null,
    val rttMs: Long? = null,
    val lost: Int = 0,
    val error: String? = null,
    val demo: Boolean = false,
) {
    val connected get() = link == LinkState.CONNECTED

    fun ageMs(now: Long): Long? = sampleTime?.let { maxOf(0, now - it) }

    /** The only reading anything may show as current. */
    fun current(now: Long, staleMs: Long): Int? =
        bpm?.takeIf { connected && sensor == SensorState.MEASURING && (ageMs(now) ?: Long.MAX_VALUE) <= staleMs }
}

data class Sample(val time: Long, val bpm: Int)

/** Readings of the last `keepMs`, in memory only. */
class History(private val keepMs: Long) {
    private val samples = ArrayDeque<Sample>()

    @Synchronized
    fun add(s: Sample) {
        if (samples.isNotEmpty() && s.time <= samples.last().time) return
        samples.addLast(s)
        while (samples.first().time < s.time - keepMs) samples.removeFirst()
    }

    @Synchronized
    fun since(time: Long): List<Sample> = samples.filter { it.time >= time }

    @Synchronized
    fun clear() = samples.clear()
}

/** What the server and the window read. */
interface HeartSource {
    val snapshot: kotlinx.coroutines.flow.StateFlow<Snapshot>
    val history: History
    val staleMs: Long
    fun now(): Long
}
