# Ember: a watch face for the CMF Watch Pro 2

A watch face in the watch's own format, like the built-in ones: no app, no loader or firmware change, and the watch
fills in every number itself. An earlier version runs on a real watch; this one is not yet tried there.

![Preview](preview.png)

Time and date, hands, heart rate (left), battery (right), steps (bottom), and an arc from 2 to 6 o'clock that fills
with the share of your calorie goal reached. With always-on display: time and hands in grey.

## Install

Close Nothing X on the phone (the watch takes one Bluetooth connection), then from the repository:

```bash
uv run --locked wp2apps face watchface/dial.bin --address <ADDRESS>
```

The watch takes six faces, the built-in ones included, so it can be full although you never added one. See what is on
it, then give up one you can spare:

```bash
uv run --locked wp2apps face --list --address <ADDRESS>
uv run --locked wp2apps face watchface/dial.bin --replace <id> --address <ADDRESS>
```

`--replace` deletes that face, then adds this one. Choose an `added` face if there is one: you can download it again.
A `built in` face stays on the watch's storage; according to FMC (another companion app) Nothing X can put it back.
Pick **Ember** the way you pick any face: long press the current face.

The install prints an `id`; `wp2apps face watchface/dial.bin --remove <id>` removes that face again.

## Colour

Long press the face, tap its gear, then **Colour**. Everything orange (ticks, calorie arc, `KCAL`, battery ring,
circles, second hand) follows the choice, the dark shades as fainter versions of it. Text, hands and the always-on
screen keep their own colours.

## Change it

`build.py` holds the whole design and writes `dial.bin` and the preview pictures:

```bash
python watchface/build.py <dir with inter-latin-500-normal.woff>    # needs Pillow and lz4
```

The lettering is Inter Medium (SIL OFL 1.1). The file format was reverse-engineered by others: fmc
(`docs/cmf-protocol.md`) and cmf-watch-utils. The file was checked with fmc's parser, its safety gate and its
renderer. The upload is `src/wp2apps/dial.py`, after cmf-watch-utils' `wf-flash`.

---

# Flux

Hours over minutes in large interlocking numerals. A boundary climbs the round screen one step a second: the colour is
faint above it and stronger below it, with the numerals in full colour throughout. After Apple's Flux face.

![Flux at four moments](flux-preview-seconds.png)

```bash
uv run --locked wp2apps face watchface/flux.bin --address <ADDRESS>
```

Change the colour in the face editor (long press the face, gear, **Colour**). The always-on screen shows the numerals
only. 64 layers; a second adds one 8 px strip and replaces nothing.

Unlike Apple's face the numerals do not turn black below the boundary. The stock firmware puts a layer that is hidden
when the face opens beneath every layer visible then, and leaves it there, so black layers cannot be kept on top. This
was read from its code (`FUN_100dd5ac` in cmf-watch-utils' decompilation) and explains the black screens of earlier
builds; this build is not yet tried on a watch. `flux.py` builds it (needs Pillow and lz4).
