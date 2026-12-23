# OBS Studio

1. Start FMC Heartbeat and check the dashboard says the server is on.
2. In OBS: **Sources → + → Browser**.
3. Leave **Local file** unchecked and paste the URL (the app's **OBS** page builds it), for example
   `http://127.0.0.1:8765/overlay?preset=hud`.
4. Width **420**, height **240**. Keep OBS's default custom CSS. The page is transparent.
5. Crop or move the source. The **compact** preset sits in the bottom right corner of the source.

The browser source needs a build of OBS with browser support. On Arch the official `obs-studio`
package may not include it; check for a **Browser** entry in the sources list.

## Geometry Dash style
`preset=gd` shows a red heart and a white number with a black outline, on a clear background. It needs
the Pusab font on the computer that runs OBS. Install it once, then restart OBS:

```sh
heartbeat/get-gd-font.sh
```

Without it the number falls back to the system font. Use `http://127.0.0.1:8765/overlay?preset=gd`.

## Options
| Parameter | Values | Default |
|---|---|---|
| `preset` | `minimal`, `hud`, `medical`, `compact`, `gd` | `minimal` |
| `color`, `accent`, `bg` | hex without `#`, or a CSS colour name. `bg=00000000` is clear | preset |
| `font` | an installed font's name | preset |
| `scale` | 0.25 to 8 (enlarge the source size to match) | 1 |
| `graph` | `0` or `1` | on for `hud` and `medical` |
| `seconds` | graph length, 30 to 3600 | 120 |
| `status` | `0` hides the status line (not the demo label) | 1 |

The number turns into `--` and the heart goes grey when there is no current reading: watch off the
wrist, link lost, reading too old, or the desktop app closed. The heart beats at the shown rate; that
is an animation, not your actual beat timing.

The "medical" preset is a look only. This is not a medical device.
