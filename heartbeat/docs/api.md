# Local API, version 1

Base address `http://127.0.0.1:8765`. Read-only: nothing a client sends changes anything.

| Request | Answer |
|---|---|
| `GET /api/v1/heart-rate` | the current status |
| `GET /api/v1/history?seconds=300` | valid readings of the last N seconds (1..86400, limited by the history setting) |
| `GET /ws` (WebSocket) | the status, on every change and at least once a second |
| `GET /overlay` | the OBS overlay |

## Status
```json
{"type":"heart_rate","version":1,"bpm":82,"timestamp":1800000000000,"valid":true,"connected":true,
 "link":"connected","sensor":"measuring","stale":false,"ageMs":420,"battery":77,"source":"watch",
 "serverTime":1800000000420}
```

| Field | Meaning |
|---|---|
| `bpm` | the current reading, or `null`. Never 0, never an old value |
| `valid` | `bpm` is current: connected, measuring, and not older than the stale limit |
| `timestamp` | when the latest reading was taken (ms since 1970), kept after it goes stale; `null` if none |
| `stale`, `ageMs` | whether that reading is older than the limit, and by the clock how old |
| `connected` | the Bluetooth session with the watch is up |
| `link` | `stopped`, `scanning`, `connecting`, `connected`, `reconnecting` |
| `sensor` | `unknown`, `starting`, `no_app`, `paused`, `no_reports`, `idle`, `measuring`, `off_wrist`, `wake_screen`, `stopped`, `closed`, `unsupported` |
| `battery` | watch battery percent, or `null` |
| `source` | `watch`, or `demo` for made-up data |

Clients should treat `bpm` as current only when `valid` is `true`, and also drop it if no message
has arrived for a few seconds.

## History
```json
{"type":"history","version":1,"samples":[{"timestamp":1800000000000,"bpm":82}]}
```
Gaps in time are gaps in the data.

## Access
- Listens on `127.0.0.1` only.
- `Host` must be `127.0.0.1`, `localhost`, `[::1]` or a configured name, and so must `Origin` if a
  client sends one. `Origin: null` (a page opened from a file) is refused.
- To allow another computer, run with `--bind 192.168.1.20` (your address). There is no password
  and no encryption: anyone who can reach the port can then read your heart rate.

A change that removes or redefines a field gets a new `version`.
