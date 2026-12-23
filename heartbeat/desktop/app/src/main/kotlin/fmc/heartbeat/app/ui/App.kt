// The window: a rail with six sections over the same state the server publishes.
package fmc.heartbeat.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import fmc.heartbeat.app.Companion
import fmc.heartbeat.core.FoundWatch
import fmc.heartbeat.core.Level
import fmc.heartbeat.core.LinkState
import fmc.heartbeat.core.Log
import fmc.heartbeat.core.Sample
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private val RED = Color(0xFFFF3B5C)
private val GREEN = Color(0xFF3DDC84)
private val AMBER = Color(0xFFFFB74D)
private val GREY = Color(0xFF8A8F98)

enum class Section(val title: String, val mark: String) {
    DASHBOARD("Dashboard", "♥"),
    DEVICE("Bluetooth", "⇄"),
    HISTORY("History", "〰"),
    OBS("OBS", "◉"),
    SETTINGS("Settings", "⚙"),
    LOGS("Logs", "≡"),
}

@Composable
fun App(companion: Companion, initial: Section = Section.DASHBOARD) {
    var section by remember { mutableStateOf(initial) }
    MaterialTheme(colorScheme = darkColorScheme(primary = RED, onPrimary = Color.White, secondary = RED, secondaryContainer = Color(0xFF4A1C26))) {
        Surface(Modifier.fillMaxSize()) {
            Row {
                NavigationRail(Modifier.fillMaxHeight()) {
                    for (s in Section.entries) {
                        NavigationRailItem(
                            selected = section == s,
                            onClick = { section = s },
                            icon = { Text(s.mark, fontSize = 20.sp) },
                            label = { Text(s.title) },
                        )
                    }
                }
                Column(Modifier.fillMaxSize().padding(24.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(section.title, style = MaterialTheme.typography.headlineMedium)
                    when (section) {
                        Section.DASHBOARD -> Dashboard(companion)
                        Section.DEVICE -> Device(companion)
                        Section.HISTORY -> HistoryPage(companion)
                        Section.OBS -> Obs(companion)
                        Section.SETTINGS -> Settings(companion)
                        Section.LOGS -> Logs()
                    }
                }
            }
        }
    }
}

/** Freshness changes with time alone, so the screen ticks. */
@Composable
private fun rememberNow(companion: Companion): Long {
    var now by remember { mutableStateOf(companion.source.now()) }
    LaunchedEffect(companion) {
        while (true) {
            now = companion.source.now()
            delay(500)
        }
    }
    return now
}

private fun time(ms: Long) =
    DateTimeFormatter.ofPattern("HH:mm:ss").format(Instant.ofEpochMilli(ms).atZone(ZoneId.systemDefault()))

@Composable
private fun Fact(label: String, value: String, dot: Color? = null) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.width(150.dp), color = GREY)
        if (dot != null) {
            Box(Modifier.size(10.dp).background(dot, CircleShape))
            Spacer(Modifier.width(8.dp))
        }
        Text(value)
    }
}

@Composable
private fun Dashboard(companion: Companion) {
    val s by companion.source.snapshot.collectAsState()
    val server by companion.server.collectAsState()
    val serverError by companion.serverError.collectAsState()
    val scope = rememberCoroutineScope()
    val now = rememberNow(companion)
    val bpm = s.current(now, companion.source.staleMs)

    if (s.demo) Text("DEMO DATA: not from a watch", color = AMBER, fontWeight = FontWeight.Bold)
    Card(Modifier.fillMaxWidth()) {
        Row(Modifier.padding(24.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("♥", color = if (bpm != null) RED else GREY, fontSize = 72.sp)
            Spacer(Modifier.width(24.dp))
            Text(bpm?.toString() ?: "--", fontSize = 112.sp, fontWeight = FontWeight.Bold, color = if (bpm != null) Color.White else GREY)
            Spacer(Modifier.width(12.dp))
            Column {
                Text("BPM", color = GREY, fontSize = 22.sp)
                Text(s.sensor.hint, color = if (bpm != null) GREEN else AMBER)
            }
        }
    }
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            val linkColour = when (s.link) {
                LinkState.CONNECTED -> GREEN
                LinkState.STOPPED -> GREY
                else -> AMBER
            }
            Fact("Watch", s.link.name.lowercase().replaceFirstChar { it.uppercase() }, linkColour)
            Fact("Last reading", s.sampleTime?.let { "${time(it)} (${(now - it).coerceAtLeast(0) / 1000} s ago)" } ?: "none yet")
            Fact(
                "Connection",
                if (s.demo) "demo" else if (s.connected) "reply in ${s.rttMs ?: "?"} ms, ${s.lost} lost" else s.error ?: "not connected",
            )
            Fact("Watch battery", s.battery?.let { "$it %" } ?: "unknown")
            Fact(
                "Server",
                serverError ?: server?.let { "port ${it.port}, ${it.clients} open" } ?: "off",
                if (server != null) GREEN else if (serverError != null) AMBER else GREY,
            )
        }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        if (s.link == LinkState.STOPPED) {
            Button(onClick = { companion.connect() }) { Text("Connect watch") }
        } else if (!s.demo) {
            OutlinedButton(onClick = { scope.launch { companion.disconnect() } }) { Text("Disconnect watch") }
        }
        if (server == null) {
            Button(onClick = { companion.serve() }) { Text("Start broadcasting") }
        } else {
            OutlinedButton(onClick = { companion.stopServing() }) { Text("Stop broadcasting") }
        }
    }
    Text("Not a medical device.", color = GREY, fontSize = 12.sp)
}

@Composable
private fun Device(companion: Companion) {
    val config by companion.config.collectAsState()
    val scope = rememberCoroutineScope()
    var scanning by remember { mutableStateOf(false) }
    var found by remember { mutableStateOf(emptyList<FoundWatch>()) }
    var error by remember { mutableStateOf<String?>(null) }

    Text("Turn the phone's Bluetooth off first: the watch accepts one connection.")
    Fact("Selected watch", config.address.ifEmpty { "the first one found" })
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Button(
            enabled = !scanning && !companion.demo,
            onClick = {
                scanning = true
                error = null
                scope.launch {
                    try {
                        // discovery and an open connection do not get along: disconnect first
                        companion.disconnect()
                        found = companion.transport.scan(8_000)
                        if (found.isEmpty()) error = "No watch found"
                    } catch (e: Exception) {
                        error = e.message
                    } finally {
                        scanning = false
                    }
                }
            },
        ) { Text(if (scanning) "Scanning…" else "Scan") }
        OutlinedButton(onClick = {
            scope.launch {
                companion.disconnect()
                companion.save(companion.config.value.copy(address = ""))
                companion.connect("")
            }
        }) { Text("Forget selection") }
    }
    error?.let { Text(it, color = AMBER) }
    for (watch in found) {
        Card(Modifier.fillMaxWidth()) {
            Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(watch.name)
                    Text("${watch.address}   ${watch.rssi?.let { "$it dBm" } ?: ""}", color = GREY)
                }
                Button(onClick = {
                    scope.launch {
                        companion.disconnect()
                        companion.connect(watch.address)
                    }
                }) { Text("Use") }
            }
        }
    }
}

@Composable
private fun HistoryPage(companion: Companion) {
    var minutes by remember { mutableStateOf(5) }
    val now = rememberNow(companion)
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for (m in listOf(1, 5, 15, 30)) FilterChip(selected = minutes == m, onClick = { minutes = m }, label = { Text("$m min") })
    }
    val samples = companion.source.history.since(now - minutes * 60_000L)
    if (samples.isEmpty()) {
        Text("No readings in this time.", color = GREY)
        return
    }
    val values = samples.map { it.bpm }
    Text("Lowest ${values.min()}   average ${values.average().toInt()}   highest ${values.max()}")
    Graph(samples, now, minutes * 60_000L, Modifier.fillMaxWidth().height(300.dp))
    Text("Kept in memory only, gone when the app closes.", color = GREY, fontSize = 12.sp)
}

@Composable
private fun Graph(samples: List<Sample>, now: Long, window: Long, modifier: Modifier) {
    Canvas(modifier) {
        val low = samples.minOf { it.bpm } - 5
        val high = samples.maxOf { it.bpm } + 5
        for (i in 0..4) {
            val y = size.height * i / 4
            drawLine(Color(0x22FFFFFF), Offset(0f, y), Offset(size.width, y))
        }
        fun point(s: Sample) = Offset(
            size.width - (now - s.time).toFloat() / window * size.width,
            size.height - (s.bpm - low).toFloat() / (high - low) * size.height,
        )
        // gaps in the data stay gaps in the line
        samples.zipWithNext().forEach { (a, b) -> if (b.time - a.time <= 3000) drawLine(RED, point(a), point(b), 3f) }
    }
}

@Composable
private fun Obs(companion: Companion) {
    val server by companion.server.collectAsState()
    var preset by remember { mutableStateOf("minimal") }
    var colour by remember { mutableStateOf("") }
    var scale by remember { mutableStateOf("1") }
    var font by remember { mutableStateOf("") }
    var graph by remember { mutableStateOf(false) }
    val clipboard = LocalClipboardManager.current
    val port = server?.port ?: companion.config.value.port
    val url = overlayUrl(port, preset, colour, scale, font, graph)

    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for ((id, name) in listOf("minimal" to "Minimal", "hud" to "Gaming HUD", "medical" to "Medical", "compact" to "Compact corner", "gd" to "Geometry Dash")) {
            FilterChip(selected = preset == id, onClick = { preset = id }, label = { Text(name) })
        }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        OutlinedTextField(colour, { colour = it }, label = { Text("Text colour (hex)") }, singleLine = true)
        OutlinedTextField(scale, { scale = it }, label = { Text("Scale") }, singleLine = true, modifier = Modifier.width(110.dp))
        OutlinedTextField(font, { font = it }, label = { Text("Font") }, singleLine = true)
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Switch(graph, { graph = it })
        Text("  Graph")
    }
    SelectionContainer { Text(url, fontFamily = FontFamily.Monospace) }
    Button(onClick = { clipboard.setText(AnnotatedString(url)) }) { Text("Copy URL") }
    if (server == null) Text("The server is off: start broadcasting on the dashboard.", color = AMBER)
    Text("In OBS: Sources → + → Browser, paste the URL, set 420 × 240. The background is transparent.")
}

internal fun overlayUrl(port: Int, preset: String, colour: String, scale: String, font: String, graph: Boolean): String {
    fun enc(s: String) = java.net.URLEncoder.encode(s, "UTF-8").replace("+", "%20")
    val parts = mutableListOf("preset=$preset", "graph=${if (graph) 1 else 0}")
    colour.trim().removePrefix("#").takeIf { it.isNotEmpty() }?.let { parts += "color=${enc(it)}" }
    scale.trim().toDoubleOrNull()?.takeIf { it != 1.0 }?.let { parts += "scale=$it" }
    font.trim().takeIf { it.isNotEmpty() }?.let { parts += "font=${enc(it)}" }
    return "http://127.0.0.1:$port/overlay?" + parts.joinToString("&")
}

@Composable
private fun Settings(companion: Companion) {
    val config by companion.config.collectAsState()
    var port by remember { mutableStateOf(config.port.toString()) }
    var stale by remember { mutableStateOf(config.staleSeconds.toString()) }
    var history by remember { mutableStateOf(config.historyMinutes.toString()) }
    var saved by remember { mutableStateOf("") }

    Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        OutlinedTextField(port, { port = it }, label = { Text("Server port") }, singleLine = true)
        OutlinedTextField(stale, { stale = it }, label = { Text("A reading is stale after (s, 2–60)") }, singleLine = true)
        OutlinedTextField(history, { history = it }, label = { Text("History length (min, 1–720)") }, singleLine = true)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Switch(config.connectOnStart, { companion.save(config.copy(connectOnStart = it)) })
            Text("  Connect to the watch at start")
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Switch(config.serveOnStart, { companion.save(config.copy(serveOnStart = it)) })
            Text("  Start broadcasting at start")
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("Log level")
            for (l in Level.entries) {
                FilterChip(config.logLevel == l, { companion.save(config.copy(logLevel = l)) }, label = { Text(l.name.lowercase()) })
            }
        }
        Button(onClick = {
            val p = port.toIntOrNull()
            val s = stale.toIntOrNull()
            val h = history.toIntOrNull()
            saved = if (p in 1..65535 && s in 2..60 && h in 1..720) {
                companion.save(config.copy(port = p!!, staleSeconds = s!!, historyMinutes = h!!))
                "Saved. Stale time and history length apply at the next start."
            } else {
                "A value is out of range."
            }
        }) { Text("Save") }
        Text(saved, color = AMBER)
        Text(
            "Listening on ${config.bind}. Only this computer can connect unless you change it in the config file.",
            color = GREY,
        )
    }
}

@Composable
private fun Logs() {
    val lines by Log.lines.collectAsState()
    Text("Diagnostics only: no heart-rate values, no secrets.", color = GREY, fontSize = 12.sp)
    SelectionContainer {
        LazyColumn(Modifier.fillMaxSize()) {
            items(lines.asReversed()) { Text(it, fontFamily = FontFamily.Monospace, fontSize = 13.sp) }
        }
    }
}
