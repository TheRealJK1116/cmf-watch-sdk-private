// Renders each section without a display, with demo data; the PNGs land in build/screenshots.
package fmc.heartbeat.app

import androidx.compose.ui.ImageComposeScene
import androidx.compose.ui.unit.Density
import fmc.heartbeat.app.ui.App
import fmc.heartbeat.app.ui.Section
import fmc.heartbeat.app.ui.overlayUrl
import fmc.heartbeat.core.Config
import java.io.File
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue
import kotlinx.coroutines.runBlocking
import org.jetbrains.skia.EncodedImageFormat

class ScreenshotTest {
    @Test fun everySectionRenders() = runBlocking {
        val companion = Companion(Config(port = 8765), demo = true)
        companion.connect()
        Thread.sleep(1500)
        val out = File("build/screenshots").apply { mkdirs() }
        for (section in Section.entries) {
            val scene = ImageComposeScene(940, 640, Density(1f)) { App(companion, section) }
            try {
                scene.render()
                val png = scene.render(1_000_000_000).encodeToData(EncodedImageFormat.PNG)!!.bytes
                assertTrue(png.size > 5_000, "$section looks empty")
                File(out, "${section.name.lowercase()}.png").writeBytes(png)
            } finally {
                scene.close()
            }
        }
        companion.shutdown()
    }

    @Test fun overlayAddress() {
        assertEquals(
            "http://127.0.0.1:8765/overlay?preset=hud&graph=1&color=ff0000&scale=1.5&font=Fira%20Sans",
            overlayUrl(8765, "hud", "#ff0000", "1.5", "Fira Sans", true),
        )
    }
}
