// The versioned JSON of the local API (heartbeat/docs/api.md).
package fmc.heartbeat.server

import fmc.heartbeat.core.HeartSource

const val API_VERSION = 1

object Api {
    fun status(source: HeartSource): String {
        val s = source.snapshot.value
        val now = source.now()
        val bpm = s.current(now, source.staleMs)
        val age = s.ageMs(now)
        return json(
            "type" to "heart_rate",
            "version" to API_VERSION,
            "bpm" to bpm,
            "timestamp" to s.sampleTime,
            "valid" to (bpm != null),
            "connected" to s.connected,
            "link" to s.link.name.lowercase(),
            "sensor" to s.sensor.name.lowercase(),
            "stale" to (age == null || age > source.staleMs),
            "ageMs" to age,
            "battery" to s.battery,
            "source" to if (s.demo) "demo" else "watch",
            "serverTime" to now,
        )
    }

    fun history(source: HeartSource, sinceMs: Long): String {
        val samples = source.history.since(source.now() - sinceMs)
            .joinToString(",", "[", "]") { json("timestamp" to it.time, "bpm" to it.bpm) }
        return """{"type":"history","version":$API_VERSION,"samples":$samples}"""
    }

    /** An object of numbers, booleans, nulls and strings. */
    fun json(vararg fields: Pair<String, Any?>): String = fields.joinToString(",", "{", "}") { (k, v) ->
        "\"$k\":" + when (v) {
            null -> "null"
            is String -> "\"" + v.flatMap {
                when {
                    it == '"' || it == '\\' -> listOf('\\', it)
                    it < ' ' -> "\\u%04x".format(it.code).toList()
                    else -> listOf(it)
                }
            }.joinToString("") + "\""
            else -> v.toString()
        }
    }
}
