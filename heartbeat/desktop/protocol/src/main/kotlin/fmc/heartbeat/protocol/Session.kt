// Port of KSession from fmctools/companion (MIT, see NOTICE), cut to what streaming needs (PING, MSG, EVENT), with
// one request at a time and the DATA_N subscription left to the transport.
package fmc.heartbeat.protocol

import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.channels.ReceiveChannel
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeoutOrNull

/** The characteristics of the watch (src/wp2apps/link.py). */
object Uuid {
    const val SHELL_WRITE = "77d4ff01-2fe2-2334-0d35-9ccd078f529c"
    const val SHELL_NOTIFY = "77d4ff02-2fe2-2334-0d35-9ccd078f529c"
    const val CMD_WRITE = "0000fff2-0000-1000-8000-00805f9b34fb"
    const val CMD_NOTIFY = "0000fff1-0000-1000-8000-00805f9b34fb"

    /** Not read, but the shell stays silent until this third subscription is in place. */
    const val DATA_NOTIFY = "02f00000-0000-0000-0000-00000000ffe2"
}

/** GATT as the session needs it. */
interface Link {
    /** Write with response. */
    suspend fun write(uuid: String, data: ByteArray)

    /** Every notification of the three notify characteristics, in order: (lower-case uuid, value). */
    fun onNotify(handler: (String, ByteArray) -> Unit)
}

object Cmd {
    const val MSG = 0x90A5
    const val PING = 0x90A7
    const val EVENT = 0xB0A6
}

class WireError(message: String) : Exception(message)

/** MSG status (wp2_core::proto::Status). */
enum class SendResult { OK, NO_APP, PAUSED, FULL, REFUSED }

data class Ping(val runningSlot: Int, val flags: Int) {
    val appRunning get() = runningSlot != 0xFF && flags and 1 != 0
    val paused get() = flags and 2 != 0
}

class Event(val seq: Int, val slot: Int, val data: ByteArray)

class Session private constructor(private val link: Link, private val key: ByteArray, private val timeoutMs: Long) {
    private val replies = Channel<Pair<Int, ByteArray>>(64)
    private val incoming = Channel<Event>(256)
    private val parser = FrameParser()
    private val one = Mutex()

    /** Messages of the watch app, in order. */
    val events: ReceiveChannel<Event> get() = incoming

    private fun feed(value: ByteArray) = synchronized(parser) {
        for (f in parser.feed(value)) {
            if (f.c1 != SYSTEM) continue
            if (f.c2 == Cmd.EVENT) {
                // another host's frames do not open with K
                val plain = open(key, f.body) ?: continue
                if (plain.size >= 3) incoming.trySend(Event(plain.u8(0), plain.u8(1), plain.copyOfRange(2, plain.size)))
            } else {
                replies.trySend(f.c2 to f.body)
            }
        }
    }

    private suspend fun request(c2: Int, payload: ByteArray): ByteArray = one.withLock {
        while (replies.tryReceive().isSuccess) Unit
        link.write(Uuid.CMD_WRITE, frame(c2, payload, key))
        withTimeoutOrNull(timeoutMs) {
            var plain: ByteArray? = null
            while (plain == null) {
                val (got, body) = replies.receive()
                if (got == c2 or 0xA000) plain = open(key, body)
            }
            plain
        } ?: throw WireError("no reply to %04X".format(c2))
    }

    suspend fun ping(): Ping {
        val r = request(Cmd.PING, bytes(0))
        if (r.size != 3 || r.u8(0) != 0) throw WireError("PING refused")
        return Ping(r.u8(1), r.u8(2))
    }

    /** One message to the running app, without retries: the caller sends again anyway. */
    suspend fun send(data: ByteArray): SendResult {
        require(data.size in 1..128) { "message must be 1..128 bytes" }
        val r = request(Cmd.MSG, bytes(0xFF) + data)
        // Status: OK 0, BAD_REQUEST, IO, SEQUENCE, CRC, BUSY, INVALID, NO_APP 7, FULL 8, PAUSED 9
        return when (r.firstOrNull()?.toInt()) {
            0 -> SendResult.OK
            7 -> SendResult.NO_APP
            8 -> SendResult.FULL
            9 -> SendResult.PAUSED
            else -> SendResult.REFUSED
        }
    }

    companion object {
        /** Reads the pairing secret (never stored), then registers with one PING so the watch sends EVENTs here. */
        suspend fun open(link: Link, timeoutMs: Long = 6000): Session {
            val shell = Channel<ByteArray>(64)
            var session: Session? = null
            val lock = Any()
            link.onNotify { uuid, value ->
                when (uuid) {
                    Uuid.SHELL_NOTIFY -> shell.trySend(value)
                    Uuid.CMD_NOTIFY -> synchronized(lock) { session }?.feed(value)
                }
            }
            var secret: String? = null
            var tries = 0
            while (secret == null) {
                link.write(Uuid.SHELL_WRITE, "AT GETSECRET\r\n".toByteArray())
                var reply = ""
                while (listOf("OK", "ERROR", "FAIL").none { it in reply }) {
                    val part = withTimeoutOrNull(timeoutMs) { shell.receive() } ?: break
                    reply += String(part)
                }
                val t = reply.trim()
                if (t.startsWith("GETSECRET:") && t.endsWith(",OK")) {
                    secret = t.removePrefix("GETSECRET:").removeSuffix(",OK")
                } else if (++tries == 3) {
                    throw WireError("no pairing secret from the watch shell")
                }
            }
            val key = channelKey(secret) ?: throw WireError("unexpected pairing secret format")
            val s = Session(link, key, timeoutMs)
            synchronized(lock) { session = s }
            try {
                s.ping()
            } catch (e: WireError) {
                throw WireError("the watch does not answer: it needs the FMC firmware with the channel key")
            }
            return s
        }
    }
}
