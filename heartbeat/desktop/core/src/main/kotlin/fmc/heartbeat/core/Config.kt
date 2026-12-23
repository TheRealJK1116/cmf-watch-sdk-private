// Settings in ~/.config/fmc-heartbeat/config.properties. No secrets and no readings.
package fmc.heartbeat.core

import java.nio.file.Files
import java.nio.file.Path
import java.util.Properties

data class Config(
    /** Bluetooth address of the watch; empty: the first one found. */
    val address: String = "",
    val bind: String = "127.0.0.1",
    val port: Int = 8765,
    /** Extra host names the server answers to (needed only with a non-local bind). */
    val allowedHosts: List<String> = emptyList(),
    val staleSeconds: Int = 5,
    val historyMinutes: Int = 30,
    val connectOnStart: Boolean = true,
    val serveOnStart: Boolean = true,
    val logLevel: Level = Level.INFO,
) {
    fun save(path: Path = defaultPath()) {
        Files.createDirectories(path.parent)
        val p = Properties()
        p["address"] = address
        p["bind"] = bind
        p["port"] = port.toString()
        p["allowedHosts"] = allowedHosts.joinToString(",")
        p["staleSeconds"] = staleSeconds.toString()
        p["historyMinutes"] = historyMinutes.toString()
        p["connectOnStart"] = connectOnStart.toString()
        p["serveOnStart"] = serveOnStart.toString()
        p["logLevel"] = logLevel.name
        Files.newBufferedWriter(path).use { p.store(it, "FMC Heartbeat") }
    }

    companion object {
        fun defaultPath(): Path {
            val base = System.getenv("XDG_CONFIG_HOME")?.takeIf { it.isNotBlank() }
                ?: (System.getProperty("user.home") + "/.config")
            return Path.of(base, "fmc-heartbeat", "config.properties")
        }

        /** A missing file or a bad value gives the default. */
        fun load(path: Path = defaultPath()): Config {
            val p = Properties()
            if (Files.exists(path)) Files.newBufferedReader(path).use { p.load(it) }
            val d = Config()
            fun int(key: String, default: Int, range: IntRange) =
                p.getProperty(key)?.trim()?.toIntOrNull()?.takeIf { it in range } ?: default
            fun flag(key: String, default: Boolean) = p.getProperty(key)?.trim()?.toBooleanStrictOrNull() ?: default
            return Config(
                address = p.getProperty("address", d.address).trim(),
                bind = p.getProperty("bind", d.bind).trim().ifEmpty { d.bind },
                port = int("port", d.port, 1..65535),
                allowedHosts = p.getProperty("allowedHosts", "").split(',').map { it.trim() }.filter { it.isNotEmpty() },
                staleSeconds = int("staleSeconds", d.staleSeconds, 2..60),
                historyMinutes = int("historyMinutes", d.historyMinutes, 1..720),
                connectOnStart = flag("connectOnStart", d.connectOnStart),
                serveOnStart = flag("serveOnStart", d.serveOnStart),
                logLevel = Level.entries.firstOrNull { it.name == p.getProperty("logLevel") } ?: d.logLevel,
            )
        }
    }
}
