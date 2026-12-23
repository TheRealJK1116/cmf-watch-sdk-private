# Dial watch face

`sdk/examples/face-dial` for the CMF Watch Pro 2: time, date and hands, heart rate (left), battery (right),
steps (bottom), and the day's calories against your goal (the arc from 2 to 6 o'clock; the dim part from 6 to 8
is decoration).

![The face](screens/dial-face.png)

Built and drawn in CI; **not yet tried on a watch**.

## Two files

The CI run "face" (Actions tab, artifact `face-dial`) has both:

| File | What it is |
|---|---|
| `face-dial.wp2app` | the watch face |
| `loader-today.wp2app` | the official loader `loader-2026-12-22-db4f5fc` plus one added call: today's calories, the goal and the last heart rate |

The stock loader does not give apps calories or heart-rate history. Without `loader-today` the face still runs:
steps and battery work, the arc stays empty and the heart shows `--`.

## Install

The loader is the program that runs all your apps, so replacing it is a bigger change than installing an app.
Keep a copy of the official one to go back to:

```bash
curl -LO https://github.com/fmctools/cmf-watch-sdk/releases/download/loader-2026-12-22-db4f5fc/loader.wp2app
```

Unzip the artifact next to it. Leave the Custom Apps menu on the watch, then:

```bash
uv run --locked wp2apps install loader-today.wp2app --address <ADDRESS>
uv run --locked wp2apps install face-dial.wp2app --address <ADDRESS>
```

On the watch, long press `face-dial` in the app list and choose **Watch face**. Choosing it again brings the
stock face back.

Go back to the official loader:

```bash
uv run --locked wp2apps install loader.wp2app --address <ADDRESS>
```

A later official loader update replaces the added call in the same way.

## Behaviour

- Heart rate is the last reading the watch stored. The face never starts the sensor, so the number can be old.
- Calories, heart rate, steps and battery are read once a minute and when the screen wakes.
- With always-on display on, screen off shows only the time and hands in grey.
