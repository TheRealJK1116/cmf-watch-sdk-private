package fmc.heartbeat.app

import fmc.heartbeat.app.ui.runWindow
import fmc.heartbeat.core.Config
import fmc.heartbeat.core.Log
import kotlin.system.exitProcess
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking

private const val USAGE = """fmc-heartbeat [options]
  --headless            no window: connect, serve, run until Ctrl-C
  --scan                list watches in range and exit
  --address AA:BB:...   connect to this watch
  --port N              server port (default 8765)
  --bind ADDRESS        listen address (default 127.0.0.1; anything else exposes your heart rate to the network)
  --allow-host NAME     extra Host/Origin name to answer (repeatable)
  --demo                made-up readings, marked as demo, to set up OBS without a watch
"""

fun main(args: Array<String>) {
    var headless = false
    var scan = false
    var demo = false
    var config = Config.load()
    val hosts = config.allowedHosts.toMutableList()
    var i = 0
    fun value(): String = args.getOrNull(++i) ?: fail("${args[i - 1]} needs a value")
    while (i < args.size) {
        when (args[i]) {
            "--headless" -> headless = true
            "--scan" -> scan = true
            "--demo" -> demo = true
            "--address" -> config = config.copy(address = value())
            "--port" -> config = config.copy(port = value().toIntOrNull()?.takeIf { it in 1..65535 } ?: fail("bad port"))
            "--bind" -> config = config.copy(bind = value())
            "--allow-host" -> hosts += value()
            "--help", "-h" -> return print(USAGE)
            else -> fail("unknown option ${args[i]}")
        }
        i++
    }
    config = config.copy(allowedHosts = hosts.distinct())
    Log.level = config.logLevel
    val companion = Companion(config, demo)

    if (scan) {
        val found = runBlocking { companion.transport.scan(8_000) }
        if (found.isEmpty()) println("no watch found") else found.forEach { println("${it.address}  ${it.name}  ${it.rssi ?: "?"} dBm") }
        exitProcess(0)
    }
    if (!headless) {
        runWindow(companion)
        exitProcess(0)
    }
    Runtime.getRuntime().addShutdownHook(Thread { runBlocking { companion.shutdown() } })
    companion.serve()
    if (companion.server.value == null) exitProcess(1)
    companion.connect()
    println("overlay: http://127.0.0.1:${companion.config.value.port}/overlay")
    runBlocking {
        var last = ""
        while (true) {
            val s = companion.source.snapshot.value
            // status only: heart-rate values are not written to logs
            val line = "${s.link.name.lowercase()}: ${s.sensor.hint}" + (s.error?.let { " ($it)" } ?: "")
            if (line != last) Log.info(line)
            last = line
            delay(500)
        }
    }
}

private fun fail(message: String): Nothing {
    System.err.println("$message\n$USAGE")
    exitProcess(2)
}
