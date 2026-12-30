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

# Contour

Hours in solid condensed numerals, minutes in three-line numerals laid over them (in the manner of the 1968 Mexico
Olympics lettering), and the date. Traced from a photo of a Galaxy Watch face, and shrunk so that no numeral
runs off the screen.

![Contour at four times, and always-on](contour-preview-times.png)

```bash
uv run --locked wp2apps face watchface/contour.bin --address <ADDRESS>
```

The screen is split: numerals in the colour on black to the left, the date in black on the colour to the right. The
colour is white to start; change it in the face editor (long press the face, gear, **Colour**). The always-on screen
shows the numerals only.

Every layer is always on screen and only picks a picture by a digit, the month or the day, as Ember does. An earlier,
larger size ran on a real watch; this one is not yet tried there. `contour.py` builds it (needs Pillow, lz4 and Roboto
Bold for the date, npm `@fontsource/roboto`, SIL OFL
1.1); the numerals are drawn by the script.

![The numerals](contour-digits.png)

---

# Vernier, recoloured

Vernier is Mehadi's face, from the FMC store, so it is not in this repository.
`vernier.py` takes your own download of it and writes a copy with a black background, a white seconds dot, and the
band, pointer line and heart (and the always-on line and minute) in the colour chosen on the watch. Not yet tried on
a watch.

```bash
uv run --locked --with lz4 --with pillow python watchface/vernier.py <downloaded .bin> vernier-mine.bin
uv run --locked wp2apps face vernier-mine.bin --address <ADDRESS>
```
