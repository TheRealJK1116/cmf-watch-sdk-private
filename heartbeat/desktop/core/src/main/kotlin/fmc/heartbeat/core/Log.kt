// Diagnostics: a short ring in memory and stderr. Heart-rate values and the pairing secret are never passed here.
package fmc.heartbeat.core

import java.time.LocalTime
import java.time.format.DateTimeFormatter
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update

enum class Level { DEBUG, INFO, WARN, ERROR }

object Log {
    private const val KEEP = 200
    private val format = DateTimeFormatter.ofPattern("HH:mm:ss")
    private val ring = MutableStateFlow(emptyList<String>())

    @Volatile var level = Level.INFO

    val lines: StateFlow<List<String>> get() = ring

    fun add(at: Level, message: String) {
        if (at < level) return
        val line = "${LocalTime.now().format(format)} ${at.name.padEnd(5)} $message"
        ring.update { (it + line).takeLast(KEEP) }
        System.err.println(line)
    }

    fun debug(m: String) = add(Level.DEBUG, m)
    fun info(m: String) = add(Level.INFO, m)
    fun warn(m: String) = add(Level.WARN, m)

    /** A Bluetooth address is personal data: only its end is logged. */
    fun redact(address: String) = "…" + address.takeLast(5)
}
