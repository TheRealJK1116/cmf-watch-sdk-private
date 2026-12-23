# First run on real hardware

Steps 1 to 8 have passed on a real watch (stub 32) and a Linux PC; 9 to 13 are not confirmed yet.
Work through these in order and stop at the first failure.

| # | Check | Expected |
|---|---|---|
| 1 | `bluetoothctl scan le` with the phone's Bluetooth off | a device named `CMF Watch Pro 2…` |
| 2 | install the watch app (README, step 1) | the app is in the watch's app list |
| 3 | open it, screen lit, watch worn | "Waiting for computer" |
| 4 | `./gradlew :app:run --args="--scan"` | the watch with its signal strength |
| 5 | `./gradlew :app:run --args="--headless"` | `connected: Measuring` |
| 6 | `curl http://127.0.0.1:8765/api/v1/heart-rate` | `"valid":true` and a plausible `bpm`; compare with the watch face |
| 7 | move about for a few minutes | the value follows, and note how often it really changes |
| 8 | leave the watch alone for 5 minutes (**Screen: Stays on**) | black after 30 s, a tap brings the picture back, `bpm` keeps changing throughout |
| 9 | walk out of range and back | `reconnecting`, then readings again, nothing old shown |
| 10 | take the watch off | `off_wrist`, `bpm: null` |
| 11 | receive a notification | `paused`, then readings again |
| 12 | Ctrl-C the desktop app, wake the watch | the watch's sensor LEDs go off within 20 s |
| 13 | one hour of streaming | note the battery drop |

## If something fails
- **Step 4 or 5 cannot connect.** The watch also has classic Bluetooth for calls, and BlueZ may
  pick that instead of LE. This is the least proven part. Run `bluetoothctl remove <address>` and try
  again; `ControllerMode = le` in `/etc/bluetooth/main.conf` forces LE (it disables classic devices
  such as headsets).
- **"the watch does not answer".** The firmware lacks the channel key.
- **Connected but `no_reports`.** The open app is not fmc-heartbeat, or the watch was never bound
  (install it with `wp2apps install`, or pair once with Nothing X).
- **`wake_screen` stays.** Raise your wrist or press the crown.

Debug logging: set `logLevel=DEBUG` in `~/.config/fmc-heartbeat/config.properties`. Logs hold no
heart-rate values and no secrets.
