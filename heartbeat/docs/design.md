# FMC Heartbeat: design, feasibility and plan

Live heart rate from a CMF Watch Pro 2 to a Linux PC and OBS Studio over Bluetooth LE, without a phone.

```
CMF Watch Pro 2                                Linux PC
┌──────────────────────┐        BLE        ┌──────────────────────────────────────────┐
│ stock fw + FMC stub  │◀── GATT, K ──────▶│ bluez     BlueZ over D-Bus (transport)   │
│ App Loader           │                   │ protocol  frames, session, HB messages   │
│ fmc-heartbeat (Rust) │                   │ core      link state, freshness, history │
└──────────────────────┘                   │ server    HTTP + WebSocket + overlay     │
                                           │ app       Compose window / headless CLI  │
                                           └──────────────┬───────────────────────────┘
                                                          │ 127.0.0.1:8765
                                                   OBS browser source
```

## 1. What the FMC sources provide

| Need | Existing mechanism | Source |
|---|---|---|
| Run our code on the watch | App Loader runs Rust `.wp2app` packages | `docs/app-guide.md` |
| Heart rate | `Api::heart_rate(on)`, `HEART` events (`delta` = bpm, `x` = worn) | `sdk/cmf-wp2-app`, `docs/abi-1.4.md` "Heart rate" |
| App ↔ computer messages | `Api::send`/`recv`, ≤ 128 bytes, `MESSAGE` events | `docs/abi-1.1.md` |
| Host without bind or popup | frames sealed with the pairing secret K | `docs/abi-1.4.md` "Writing a host" |
| Reference host | Python (`src/wp2apps/{link,channel}.py`), Kotlin (fmctools/companion `wire/`, MIT) | |

The desktop `protocol` module is a port of the companion's `wire/` package. No new BLE
characteristic or watch protocol command is introduced. The only new thing on the wire is the
payload of our own app's messages ([protocol.md](protocol.md)).

## 2. Feasibility

| Question | Answer | Confidence |
|---|---|---|
| PC connects directly, no phone | Yes. Scan, subscribe, `AT GETSECRET`, `PING`, `MSG`/`EVENT`. The watch takes one BLE central, so the phone's Bluetooth must be off. | Proven by FMC from macOS and iOS. **Linux/BlueZ is untested by FMC.** |
| Stock watch without FMC | No. It needs the patched firmware (stub with channel key, 2026-11-13 or later) and the App Loader (2026-11-14 or later for heart rate). | From source |
| One-time pairing | The app can only send if the watch has been bound at least once since factory reset (for example by Nothing X). Otherwise `send` returns -107. | From source |
| Sampling rate | One `HEART` event per 1000 ms, copied from a stock value that changes only on non-zero readings. **1 Hz is the delivery rate. The optical sensor's real update rate is unknown**, and a value may be held for some seconds. | From source |
| Screen off / AOD | The app keeps running and keeps receiving `HEART`. | Emulator tests (no optical sensor model). **Readings with a dark panel are unverified on hardware**; `docs/recon.md` records one earlier failure, since addressed. |
| Background measurement | None. Only while the app runs and is not paused. A call, notification popup, exit or crash stops it. | From source |
| Stock firmware alternative | Gadgetbridge and RE notes show stored samples (about one a minute) and an unverified "live" opcode. Not used. | Third-party |
| Security | Anyone in BLE range can read K from the watch. K gives no secrecy against a nearby attacker. | From source |

### What must be checked on a real watch
1. BlueZ: discovery, notifications, MTU and long writes.
2. Whether readings keep changing with the panel off, and how soon the first one arrives.
3. Battery drain per hour of streaming.
4. Behaviour during a stock workout or stock heart-rate screen.

### Build environment
The development sandbox has no Rust, no Gradle repository access and no Bluetooth. The watch app
and the Gradle build are compiled in GitHub Actions. BlueZ is exercised against a fake watch on a
private D-Bus. None of that replaces a test on real hardware, and the FMC emulator cannot be used
here because it needs stock firmware dumps.

## 3. APIs

### Watch (Rust, `cmf_wp2_app`)
`entry!`, `app_features!`, `app_icon!`; `event(timeout)`, `now()`, `send`, `recv`, `battery()`,
`heart_rate(on) -> i32` (0, or -22 on an old loader), `widget`, `lv()` with `stock::*` native
widgets. Events used: `HEART`, `MESSAGE`, `PAUSE`, `RESUME`, `BUTTON`, `LV`.

### Desktop (Kotlin interfaces)
```kotlin
interface WatchTransport {                       // one per OS: BlueZ now, others later
    suspend fun scan(timeoutMs: Long): List<FoundWatch>
    suspend fun connect(address: String): WatchLink
}
interface WatchLink : Link {                     // write(), onNotify()
    suspend fun disconnect()
    val isConnected: Boolean
}
class HeartbeatService(transport, settings) {    // state: StateFlow<Snapshot>
    fun start(); suspend fun stop()
}
```

## 4. Behaviour rules
- **Missing is not zero.** No reading is `bpm: null, valid: false`.
- **Old is not current.** A reading older than the stale limit (5 s by default) is reported invalid.
  Each connection uses a new epoch, so messages queued on the watch before a drop are discarded.
- **Battery.** The sensor runs only while the computer holds a lease (renewed every 5 s, expires
  after 20 s). If the computer disappears, the watch turns the sensor off and waits.
- **Screen.** On the first hardware run a dark screen paused the app, so the app keeps the screen on
  while it holds a lease (switchable on the watch). The cause of the pause is not yet known.
  To spend less on it, the app covers its picture in black after 30 s until tapped.
- **Privacy.** Heart rate stays in memory. It is not logged and not written to disk. The pairing
  secret is read on each connection and never stored. The server listens on 127.0.0.1 and checks
  `Host` and `Origin`, so an ordinary web page cannot read it.
- **Not a medical device.**

## 5. Plan and test gates

| Milestone | Deliverable | Tested by |
|---|---|---|
| M1 | Watch app `sdk/examples/fmc-heartbeat` | Host unit tests of its logic; ARM build and package in CI; **on-watch check by the owner** |
| M2 | BlueZ transport + K session | Python-reference test vectors; fake watch on a private D-Bus in CI; **real watch by the owner** |
| M3 | Readings reach the PC | Fake-watch tests including drop, reconnect, stale |
| M4 | WebSocket + JSON API | Real sockets against the server |
| M5 | OBS overlay | State-logic tests, live preview with labelled demo data |
| M6 | Compose GUI, configuration, packaging | CI build and offscreen render |

Installing anything on a physical watch is the owner's step (`AGENTS.md`, hard rule 1).
