// HTTP and WebSocket on one local port, on the JDK alone. Read-only: nothing a client sends changes anything.
package fmc.heartbeat.server

import fmc.heartbeat.core.HeartSource
import fmc.heartbeat.core.Log
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.security.MessageDigest
import java.util.Base64
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.Semaphore

class Server(
    private val source: HeartSource,
    private val bind: String = "127.0.0.1",
    private val requestedPort: Int = 8765,
    allowedHosts: List<String> = emptyList(),
) {
    private val hosts = (listOf("127.0.0.1", "localhost", "[::1]") +
        listOf(bind).filter { it != "0.0.0.0" && it != "::" } + allowedHosts).map { it.lowercase() }.toSet()
    private var socket: ServerSocket? = null
    private val open = ConcurrentHashMap.newKeySet<Socket>()
    private val slots = Semaphore(32)

    val running get() = socket != null
    val port get() = socket?.localPort ?: requestedPort
    val clients get() = open.size

    /** Throws if the port is taken. */
    fun start() {
        if (socket != null) return
        val s = ServerSocket()
        s.reuseAddress = true
        s.bind(InetSocketAddress(InetAddress.getByName(bind), requestedPort))
        socket = s
        val pool = Executors.newCachedThreadPool { r -> Thread(r, "heartbeat-http").apply { isDaemon = true } }
        pool.execute {
            while (!s.isClosed) {
                val client = try { s.accept() } catch (_: IOException) { break }
                if (!slots.tryAcquire()) {
                    client.close()
                    continue
                }
                open.add(client)
                pool.execute {
                    try {
                        client.use { handle(it) }
                    } catch (e: IOException) {
                        Log.debug("client: ${e.message}")
                    } finally {
                        open.remove(client)
                        slots.release()
                    }
                }
            }
            pool.shutdown()
        }
        Log.info("server on http://$bind:$port")
        if (!InetAddress.getByName(bind).isLoopbackAddress) {
            Log.warn("listening beyond this computer: anyone who can reach this port can read the heart rate")
        }
    }

    fun stop() {
        socket?.close()
        socket = null
        open.forEach { runCatching { it.close() } }
    }

    private class Request(val method: String, val path: String, val query: String, val headers: Map<String, String>)

    private fun readLine(input: InputStream): String? {
        val line = StringBuilder()
        while (true) {
            val c = input.read()
            if (c < 0) return null
            if (c == '\n'.code) return line.toString().trimEnd('\r')
            line.append(c.toChar())
            if (line.length > 4096) return null
        }
    }

    private fun readRequest(input: InputStream): Request? {
        val first = readLine(input)?.split(' ') ?: return null
        if (first.size != 3) return null
        val headers = HashMap<String, String>()
        while (true) {
            val line = readLine(input) ?: return null
            if (line.isEmpty()) break
            if (headers.size >= 64) return null
            headers[line.substringBefore(':').trim().lowercase()] = line.substringAfter(':', "").trim()
        }
        val target = first[1]
        return Request(first[0], target.substringBefore('?'), target.substringAfter('?', ""), headers)
    }

    /** `host`, `host:port`, `[::1]:port` without the port. */
    private fun hostOf(authority: String) =
        (if (authority.startsWith("[")) authority.substringBefore("]") + "]" else authority.substringBefore(':')).lowercase()

    /**
     * Keeps other web pages away from the heart rate: `Host` must be ours (no DNS rebinding), and a browser's
     * `Origin`, which every WebSocket carries, must be one of our hosts too. Tools without `Origin` are fine.
     */
    private fun allowed(r: Request): Boolean {
        val host = r.headers["host"] ?: return false
        if (hostOf(host) !in hosts) return false
        val origin = r.headers["origin"] ?: return true
        val authority = origin.substringAfter("://", "")
        return authority.isNotEmpty() && hostOf(authority) in hosts
    }

    private fun handle(client: Socket) {
        client.soTimeout = 10_000
        client.tcpNoDelay = true
        val input = client.getInputStream().buffered()
        val out = client.getOutputStream()
        val r = readRequest(input) ?: return
        if (!allowed(r)) return respond(out, "403 Forbidden", "text/plain", "forbidden\n".toByteArray())
        if (r.method != "GET") return respond(out, "405 Method Not Allowed", "text/plain", "GET only\n".toByteArray())
        if (r.path == "/ws") return webSocket(client, r, input, out)
        val json = "application/json"
        when (r.path) {
            "/api/v1/heart-rate" -> respond(out, "200 OK", json, Api.status(source).toByteArray())
            "/api/v1/history" -> {
                val seconds = query(r.query, "seconds")?.toLongOrNull()?.coerceIn(1, 86_400) ?: 300
                respond(out, "200 OK", json, Api.history(source, seconds * 1000).toByteArray())
            }
            "/", "/overlay", "/overlay/" -> resource(out, "index.html", "text/html; charset=utf-8")
            "/overlay/overlay.js" -> resource(out, "overlay.js", "text/javascript; charset=utf-8")
            "/overlay/state.js" -> resource(out, "state.js", "text/javascript; charset=utf-8")
            "/overlay/overlay.css" -> resource(out, "overlay.css", "text/css; charset=utf-8")
            else -> respond(out, "404 Not Found", "text/plain", "not found\n".toByteArray())
        }
    }

    private fun query(q: String, key: String) =
        q.split('&').firstOrNull { it.substringBefore('=') == key }?.substringAfter('=', "")

    private fun resource(out: OutputStream, name: String, type: String) {
        val body = javaClass.getResourceAsStream("/overlay/$name")?.use { it.readBytes() }
            ?: return respond(out, "404 Not Found", "text/plain", "not found\n".toByteArray())
        respond(out, "200 OK", type, body)
    }

    private fun respond(out: OutputStream, status: String, type: String, body: ByteArray) {
        out.write(
            ("HTTP/1.1 $status\r\nContent-Type: $type\r\nContent-Length: ${body.size}\r\n" +
                "Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\n\r\n").toByteArray(),
        )
        out.write(body)
        out.flush()
    }

    private fun webSocket(client: Socket, r: Request, input: InputStream, out: OutputStream) {
        val key = r.headers["sec-websocket-key"]
        if (key == null || !r.headers["upgrade"].equals("websocket", ignoreCase = true)) {
            return respond(out, "426 Upgrade Required", "text/plain", "WebSocket only\n".toByteArray())
        }
        val accept = Base64.getEncoder().encodeToString(
            MessageDigest.getInstance("SHA-1").digest((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").toByteArray()),
        )
        out.write(
            ("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n" +
                "Sec-WebSocket-Accept: $accept\r\n\r\n").toByteArray(),
        )
        out.flush()
        client.soTimeout = 0
        val writer = Thread {
            try {
                var seen: Any? = null
                var sentAt = 0L
                while (!client.isClosed) {
                    val current = source.snapshot.value
                    val now = System.currentTimeMillis()
                    // on change, and every second so that a client sees a reading age and can tell we are alive
                    if (current != seen || now - sentAt >= 1000) {
                        send(out, 0x1, Api.status(source).toByteArray())
                        seen = current
                        sentAt = now
                    }
                    Thread.sleep(100)
                }
            } catch (_: IOException) {
                runCatching { client.close() }
            } catch (_: InterruptedException) {
            }
        }.apply { isDaemon = true; start() }
        try {
            while (true) {
                val (opcode, payload) = read(input) ?: break
                if (opcode == 0x8) {
                    send(out, 0x8, payload)
                    break
                }
                if (opcode == 0x9) send(out, 0xA, payload)
            }
        } finally {
            writer.interrupt()
        }
    }

    private fun send(out: OutputStream, opcode: Int, payload: ByteArray) = synchronized(out) {
        out.write(0x80 or opcode)
        if (payload.size < 126) {
            out.write(payload.size)
        } else {
            out.write(126)
            out.write(payload.size shr 8)
            out.write(payload.size)
        }
        out.write(payload)
        out.flush()
    }

    /** A frame of a client: always masked, and small, as it has nothing to say. */
    private fun read(input: InputStream): Pair<Int, ByteArray>? {
        val first = input.read()
        val second = input.read()
        if (first < 0 || second < 0 || second and 0x80 == 0) return null
        var length = second and 0x7F
        if (length == 127) return null
        if (length == 126) length = (input.read() shl 8) or input.read()
        if (length !in 0..4096) return null
        val mask = input.readNBytes(4)
        val data = input.readNBytes(length)
        if (mask.size != 4 || data.size != length) return null
        for (i in data.indices) data[i] = (data[i].toInt() xor mask[i % 4].toInt()).toByte()
        return (first and 0x0F) to data
    }
}
