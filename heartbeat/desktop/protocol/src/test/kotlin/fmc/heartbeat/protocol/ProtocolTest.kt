package fmc.heartbeat.protocol

import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertNull

private fun h(s: String) = hex(s.replace(" ", ""))

/** Frames made by the reference host, src/wp2apps/link.py, with K = 00 01 … 0f. */
class ProtocolTest {
    private val key = ByteArray(16) { it.toByte() }
    private val ping = h("f50010ffff0001000190a7d7a03ccf08ff2d1d1569f9684f3d6223")
    private val event = h("f50020ffff00010001b0a6d0d44fd81606845b919287a2639e64d7e83a30c4651dcedafc79c1208d5d3817")
    private val report = h("48 01 81 44 33 22 11 07 00 40 e2 01 00 01 01 52 5a 00")

    @Test fun frameMatchesPython() = assertContentEquals(ping, frame(Cmd.PING, bytes(0), key))

    @Test fun eventFromPythonOpensInPieces() {
        val parser = FrameParser()
        val frames = event.toList().chunked(7).flatMap { parser.feed(it.toByteArray()) }
        val f = frames.single()
        assertEquals(Cmd.EVENT, f.c2)
        assertContentEquals(bytes(3, 0) + report, open(key, f.body))
        assertNull(open(ByteArray(16), f.body))
    }

    // the vectors of heartbeat/docs/protocol.md, also asserted by the watch app
    @Test fun messages() {
        assertContentEquals(h("48 01 01 44 33 22 11 14"), Heartbeat.lease(0x11223344, 20))
        assertContentEquals(h("48 01 02 44 33 22 11"), Heartbeat.stop(0x11223344))
        assertEquals(Report(0x11223344, 7, 123456, WatchState.MEASURING, true, 82, 90), Heartbeat.parse(report))
    }

    @Test fun noReadingIsNullNotZero() {
        fun with(index: Int, value: Int) = Heartbeat.parse(report.clone().also { it[index] = value.toByte() })!!
        assertNull(with(15, 0).bpm)
        assertNull(with(14, 0).bpm)
        assertNull(with(13, WatchState.IDLE.ordinal).bpm)
        assertNull(with(16, 255).battery)
        assertNull(Heartbeat.parse(report.copyOf(17)))
        assertNull(Heartbeat.parse(report.clone().also { it[1] = 2 }))
    }
}
