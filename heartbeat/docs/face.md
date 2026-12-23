# Dial watch face

`sdk/examples/face-dial` for the CMF Watch Pro 2: time, date and hands, heart rate (left), battery (right),
steps (bottom), and the day's calories against your goal (the arc from 2 to 6 o'clock; the dim part from 6 to 8
is decoration).

![The face](screens/dial-face.png)

Built and drawn in CI; **not yet tried on a watch**.

## Install

No loader or firmware change: it runs on the official loader (release `loader-2026-12-22` or newer, for steps).
The CI run "face" (Actions tab, artifact `face-dial`) has `face-dial.wp2app`; or build it with
`scripts/build-app face-dial 1`.

```bash
uv run --locked wp2apps install face-dial.wp2app --address <ADDRESS>
```

On the watch, long press `face-dial` in the app list and choose **Watch face**. Choosing it again brings the
stock face back.

## Where the numbers come from

- Steps and battery: the SDK's calls.
- Calories, the calorie goal and the last heart rate: the SDK has no call for them, so the face reads the stock
  firmware's own values in RAM (addresses in `src/main.rs`, found in `docs/recon.md`). It only reads. The
  addresses belong to this firmware; after a firmware change they would need checking.
- Heart rate is the last reading the watch stored. The face never starts the sensor, so the number can be old.
- Values refresh once a minute and when the screen wakes.
- With always-on display on, screen off shows only the time and hands in grey.
