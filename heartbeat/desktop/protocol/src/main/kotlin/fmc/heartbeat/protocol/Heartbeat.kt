// HB1, the messages of the fmc-heartbeat watch app (heartbeat/docs/protocol.md).
package fmc.heartbeat.protocol

enum class WatchState { IDLE, MEASURING, UNSUPPORTED, STOPPED, CLOSING, WAKE_SCREEN }

data class Report(
    val epoch: Long,
    val seq: Int,
    /** The watch's millisecond clock (u32, wraps). */
    val watchMs: Long,
    val state: WatchState,
    val worn: Boolean,
    /** null: no reading. Never 0. */
    val bpm: Int?,
    val battery: Int?,
)

object Heartbeat {
    private const val MAGIC = 0x48
    private const val VERSION = 1

    fun lease(epoch: Long, seconds: Int): ByteArray {
        require(seconds in 1..120)
        return buf { u8(MAGIC); u8(VERSION); u8(1); le32(epoch); u8(seconds) }
    }

    fun stop(epoch: Long): ByteArray = buf { u8(MAGIC); u8(VERSION); u8(2); le32(epoch) }

    fun parse(m: ByteArray): Report? {
        if (m.size != 18 || m.u8(0) != MAGIC || m.u8(1) != VERSION || m.u8(2) != 0x81) return null
        val state = WatchState.entries.getOrNull(m.u8(13)) ?: return null
        val worn = m.u8(14) and 1 != 0
        return Report(
            epoch = m.le32(3),
            seq = m.le16(7),
            watchMs = m.le32(9),
            state = state,
            worn = worn,
            bpm = m.u8(15).takeIf { it > 0 && worn && state == WatchState.MEASURING },
            battery = m.u8(16).takeIf { it <= 100 },
        )
    }
}
