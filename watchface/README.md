# Ember: a watch face for the CMF Watch Pro 2

A watch face in the watch's own format, like the built-in ones: no app, no loader or firmware change, and the watch
fills in every number itself. **Not yet tried on a watch.**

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
A `built in` face leaves the list but its file stays on the watch; I know no way to put it back short of a factory
reset. Pick **Ember** the way you pick any face: long press the current face.

The install prints an `id`; `wp2apps face watchface/dial.bin --remove <id>` removes that face again.

## Change it

`build.py` holds the whole design and writes `dial.bin` and the preview pictures:

```bash
python watchface/build.py <dir with inter-latin-500-normal.woff>    # needs Pillow and lz4
```

The lettering is Inter Medium (SIL OFL 1.1). The file format was reverse-engineered by others: fmc
(`docs/cmf-protocol.md`) and cmf-watch-utils. The file was checked with fmc's parser, its safety gate and its
renderer. The upload is `src/wp2apps/dial.py`, after cmf-watch-utils' `wf-flash`.
