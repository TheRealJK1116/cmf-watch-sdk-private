package fmc.heartbeat.server

import fmc.heartbeat.core.HeartSource
import fmc.heartbeat.core.History
import fmc.heartbeat.core.LinkState
import fmc.heartbeat.core.Sample
import fmc.heartbeat.core.SensorState
import fmc.heartbeat.core.Snapshot
import java.net.Socket
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue
import kotlinx.coroutines.flow.MutableStateFlow

class ServerTest {
    private class Fixed : HeartSource {
        override val snapshot = MutableStateFlow(
            Snapshot(LinkState.CONNECTED, SensorState.MEASURING, "AA:BB:CC:DD:EE:FF", 82, 1_800_000_000_000, 90),
        )
        override val history = History(60_000).apply { add(Sample(1_800_000_000_000, 82)) }
        override val staleMs = 5_000L

        @Volatile var time = 1_800_000_001_000
        override fun now() = time
    }

    private fun <T> serving(body: (Fixed, Server) -> T): T {
        val source = Fixed()
        val server = Server(source, requestedPort = 0)
        server.start()
        try {
            return body(source, server)
        } finally {
            server.stop()
        }
    }

    private fun request(server: Server, path: String, host: String = "127.0.0.1", extra: String = ""): String =
        Socket("127.0.0.1", server.port).use { s ->
            s.soTimeout = 3000
            s.getOutputStream().write("GET $path HTTP/1.1\r\nHost: $host\r\n$extra\r\n".toByteArray())
            String(s.getInputStream().readAllBytes())
        }

    @Test fun currentReading() = serving { source, server ->
        val body = request(server, "/api/v1/heart-rate").substringAfter("\r\n\r\n")
        for (part in listOf(
            "\"type\":\"heart_rate\"", "\"version\":1", "\"bpm\":82", "\"timestamp\":1800000000000", "\"valid\":true",
            "\"connected\":true", "\"sensor\":\"measuring\"", "\"stale\":false", "\"source\":\"watch\"",
        )) assertTrue(part in body, "$part in $body")
        assertTrue("AA:BB" !in body, "the address is not published")
        source.time += 10_000
        val later = request(server, "/api/v1/heart-rate")
        assertTrue("\"bpm\":null" in later && "\"valid\":false" in later && "\"stale\":true" in later, later)
    }

    @Test fun historyAndOverlay() = serving { _, server ->
        assertTrue("\"samples\":[{\"timestamp\":1800000000000,\"bpm\":82}]" in request(server, "/api/v1/history?seconds=60"))
        assertTrue("overlay.js" in request(server, "/overlay?preset=hud"))
        assertTrue("HeartbeatState" in request(server, "/overlay/state.js"))
        assertTrue(request(server, "/overlay/../etc/passwd").startsWith("HTTP/1.1 404"))
    }

    @Test fun otherPagesAreKeptOut() = serving { _, server ->
        fun status(host: String, extra: String = "") = request(server, "/api/v1/heart-rate", host, extra).substring(9, 12)
        assertEquals("200", status("localhost:${server.port}"))
        assertEquals("403", status("evil.example"))
        assertEquals("403", status("127.0.0.1", "Origin: http://evil.example\r\n"))
        assertEquals("403", status("127.0.0.1", "Origin: null\r\n"))
        assertEquals("200", status("127.0.0.1", "Origin: http://127.0.0.1:${server.port}\r\n"))
    }

    @Test fun webSocket() = serving { source, server ->
        Socket("127.0.0.1", server.port).use { s ->
            s.soTimeout = 3000
            s.getOutputStream().write(
                ("GET /ws HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n" +
                    "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n").toByteArray(),
            )
            val input = s.getInputStream()
            val head = StringBuilder()
            while (!head.endsWith("\r\n\r\n")) head.append(input.read().toChar())
            // the example of RFC 6455
            assertTrue("s3pPLMBiTxaQ9kYGzzhZRbK+xOo=" in head)
            fun message(): String {
                assertEquals(0x81, input.read())
                var length = input.read()
                if (length == 126) length = (input.read() shl 8) or input.read()
                return String(input.readNBytes(length))
            }
            assertTrue("\"bpm\":82" in message())
            source.snapshot.value = source.snapshot.value.copy(link = LinkState.RECONNECTING, bpm = null)
            var next = message()
            while ("\"connected\":true" in next) next = message()
            assertTrue("\"bpm\":null" in next && "\"valid\":false" in next)
            // a masked close frame is answered
            s.getOutputStream().write(byteArrayOf(0x88.toByte(), 0x80.toByte(), 1, 2, 3, 4))
            var first = input.read()
            while (first == 0x81) {
                var length = input.read()
                if (length == 126) length = (input.read() shl 8) or input.read()
                input.readNBytes(length)
                first = input.read()
            }
            assertEquals(0x88, first)
        }
    }
}
