// The watch as the service sees it: the shell's GETSECRET, the stub's PING and MSG, the app's EVENT reports.
package fmc.heartbeat.core

import fmc.heartbeat.protocol.Cmd
import fmc.heartbeat.protocol.FrameParser
import fmc.heartbeat.protocol.Uuid
import fmc.heartbeat.protocol.buf
import fmc.heartbeat.protocol.bytes
import fmc.heartbeat.protocol.frame
import fmc.heartbeat.protocol.le32
import fmc.heartbeat.protocol.open
import fmc.heartbeat.protocol.u8

class FakeWatch : WatchTransport {
    private val key = ByteArray(16) { it.toByte() }

    @Volatile var appRunning = true
    @Volatile var silent = false
    @Volatile var refuseConnect = false
    @Volatile var current: FakeLink? = null
    @Volatile var epoch = 0L
    @Volatile var connections = 0
    @Volatile var stops = 0
    private var seq = 0

    override suspend fun scan(timeoutMs: Long) = listOf(FoundWatch("AA:BB:CC:DD:EE:FF", WATCH_NAME, -60))

    override suspend fun connect(address: String): WatchLink {
        if (refuseConnect) error("not in range")
        connections++
        return FakeLink().also { current = it }
    }

    /** One report of the app. */
    fun report(bpm: Int, state: Int = 1, worn: Boolean = true, watchMs: Long, forEpoch: Long = epoch) {
        val data = buf {
            u8(0x48); u8(1); u8(0x81); le32(forEpoch); le16(seq); le32(watchMs); u8(state); u8(if (worn) 1 else 0)
            u8(bpm); u8(77); u8(0)
        }
        val plain = bytes(seq++ and 0xFF, 0) + data
        current?.notify(Uuid.CMD_NOTIFY, frame(Cmd.EVENT, plain, key))
    }

    fun drop() {
        current?.alive = false
    }

    inner class FakeLink : WatchLink {
        @Volatile var alive = true
        private var handler: (String, ByteArray) -> Unit = { _, _ -> }
        private val parser = FrameParser()

        override val isConnected get() = alive

        override fun onNotify(handler: (String, ByteArray) -> Unit) {
            this.handler = handler
        }

        fun notify(uuid: String, value: ByteArray) {
            if (alive) value.toList().chunked(20).forEach { handler(uuid, it.toByteArray()) }
        }

        override suspend fun write(uuid: String, data: ByteArray) {
            check(alive) { "not connected" }
            if (silent) return
            if (uuid == Uuid.SHELL_WRITE) {
                val secret = key.joinToString("") { "%02x".format(it) }
                return notify(Uuid.SHELL_NOTIFY, "GETSECRET:$secret,OK".toByteArray())
            }
            for (f in parser.feed(data)) {
                val plain = open(key, f.body) ?: continue
                val reply = when (f.c2) {
                    Cmd.PING -> bytes(0, if (appRunning) 0 else 0xFF, if (appRunning) 1 else 0)
                    Cmd.MSG -> {
                        val message = plain.copyOfRange(1, plain.size)
                        if (appRunning) {
                            if (message.u8(2) == 1) epoch = message.le32(3)
                            if (message.u8(2) == 2) stops++
                        }
                        bytes(if (appRunning) 0 else 7)
                    }
                    else -> continue
                }
                notify(Uuid.CMD_NOTIFY, frame(f.c2 or 0xA000, reply, key))
            }
        }

        override suspend fun disconnect() {
            alive = false
        }
    }
}
