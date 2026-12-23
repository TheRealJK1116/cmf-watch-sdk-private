package fmc.heartbeat.app.ui

import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Window
import androidx.compose.ui.window.application
import androidx.compose.ui.window.rememberWindowState
import fmc.heartbeat.app.Companion
import kotlinx.coroutines.launch

fun runWindow(companion: Companion) {
    val c = companion.config.value
    if (c.serveOnStart) companion.serve()
    if (c.connectOnStart || companion.demo) companion.connect()
    application(exitProcessOnExit = false) {
        val scope = rememberCoroutineScope()
        Window(
            onCloseRequest = {
                scope.launch {
                    companion.shutdown()
                    exitApplication()
                }
            },
            title = "FMC Heartbeat",
            state = rememberWindowState(size = DpSize(940.dp, 640.dp)),
        ) {
            App(companion)
        }
    }
}
