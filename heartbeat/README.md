# FMC Heartbeat

Live heart rate from a CMF Watch Pro 2 to a Linux PC and OBS Studio, directly over Bluetooth LE.
No phone and no Nothing X at runtime. **Not a medical device.**

> **Status: early.** On a real CMF Watch Pro 2 and a Linux PC, live readings work and keep coming
> with the screen held on for 5 minutes. OBS, reconnecting, off-wrist, notifications and battery drain
> are not yet confirmed on hardware; see [docs/testing.md](docs/testing.md).

| Part | Where |
|---|---|
| Watch app (Rust) | [`sdk/examples/fmc-heartbeat`](../sdk/examples/fmc-heartbeat) |
| Desktop app (Kotlin, Compose) | [`desktop/`](desktop) |
| Design and feasibility | [docs/design.md](docs/design.md) |
| Watch ↔ computer messages | [docs/protocol.md](docs/protocol.md) |
| HTTP and WebSocket API | [docs/api.md](docs/api.md) |
| OBS setup | [docs/obs.md](docs/obs.md) |

## You need
- A CMF Watch Pro 2 with the FMC patched firmware (stub of 2026-11-13 or later) and App Loader
  (2026-11-14 or later). See [`docs/ota.md`](../docs/ota.md). Flashing is at your own risk.
- Linux with BlueZ, and a Bluetooth LE adapter.
- Arch / CachyOS packages: `sudo pacman -S jdk21-openjdk bluez bluez-utils`, then
  `sudo systemctl enable --now bluetooth`.

## 1. Watch app
Either download `fmc-heartbeat-watch-app` from the latest **heartbeat** run in GitHub Actions, or
build it (also needs `rustup llvm resvg uv`):

```sh
rustup target add thumbv7em-none-eabi
scripts/build-app fmc-heartbeat 1          # -> target/fmc-heartbeat.wp2app
```

Install it, with the phone's Bluetooth off:

```sh
uv run --locked wp2apps scan --show-address
uv run --locked wp2apps install target/fmc-heartbeat.wp2app --address AA:BB:CC:DD:EE:FF
```

The install binds to the watch, which shows a "Paired" popup; close it. That bind also covers the
one-time pairing the app needs before it can send.

## 2. Desktop app
Run these in `heartbeat/desktop` (the first build downloads Gradle and the libraries):

```sh
./gradlew :app:run                                   # the window
./gradlew :app:run --args="--headless"               # no window
./gradlew :app:packageUberJarForCurrentOS            # a jar in app/build/compose/jars/
java -jar app/build/compose/jars/*.jar --help
```

## 3. Use it
1. Turn the phone's Bluetooth off. The watch accepts one connection.
2. Open **fmc-heartbeat** on the watch while the screen is lit, and wear the watch.
3. Start the desktop app. It finds the watch, connects and reconnects by itself.
4. Add the overlay to OBS ([docs/obs.md](docs/obs.md)).

Pressing back on the watch closes the app and stops the sensor. The **Sharing** row on the watch
switches sharing off without closing it.

To try OBS without a watch: `--demo`. Every screen then says the data is made up.

## Limits
- At most one value a second. How often the watch's sensor really updates is not known, and a value
  may be held for a few seconds.
- The watch starts and stops its sensor only while the screen is lit. If it was off when the computer
  connected, the window says **Wake the watch screen**. After the computer disconnects with the
  screen off, the sensor stops at the next wake.
- A call or notification popup on the watch pauses the readings.
- **A dark screen can pause the app** (seen on hardware, about 10 s after the screen went off). So the
  screen stays on while the computer is reading, which uses noticeably more battery; charge the watch
  for long sessions. The **Screen** row on the watch switches this to *Sleeps*. Don't blank the screen
  by hand while streaming.
- To save power the app's picture **goes black 30 s after launch or the last tap**; tap to bring it
  back. The panel stays on behind it (so do the sensor and Bluetooth). The saving is not measured.

## Tests
```sh
cd sdk && cargo test -p fmc-heartbeat --target x86_64-unknown-linux-gnu
cd heartbeat/desktop && ./gradlew test
node --test heartbeat/overlay-test/state.test.js
# from the repository root, needs dbus-daemon and the jar
uv run --locked python heartbeat/e2e/run.py heartbeat/desktop/app/build/compose/jars/*.jar
```
CI (`.github/workflows/heartbeat-ci.yml`) runs all four.

![Dashboard with demo data](docs/screens/dashboard.png)
