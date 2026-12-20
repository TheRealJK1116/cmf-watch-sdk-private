# figOS apps in a WP2A package

A figOS app is a WebAssembly module written against figOS's `tools/wasm/figos_app.h`. A watch with the figOS
firmware runs it in a sandbox. To travel the way every other app travels (the FMC store, `wp2apps install`, the
stub's BEGIN/DATA/END), it is wrapped in a WP2A package of its own kind.

## The package

- The header is the usual WP2A one (`package.HEADER`) with `kind = 3` (`KIND_WASM`).
- The image is the `.wasm` module, unchanged. There are no relocations and no icon or widget trailer.
- The name is the module manifest's `id`, the custom section `figos_app` that `FIG_APP(id, name, seed, icon)`
  writes. figOS installs the app under that id, and an update keeps the same name.
- The image is at most `APP_SIZE` (128 KiB).

```bash
wp2apps pack tally.wasm --kind wasm --version 1 --output tally.wp2app
wp2apps install tally.wp2app      # only onto a watch that runs figOS
```

`package.pack_wasm(wasm, version=)` does the same from Python, and `package.figos_manifest(wasm)` reads the manifest.

## Which watch takes which package

| Package | A stock watch with a stub (FMC, Cinder) | A figOS watch |
| --- | --- | --- |
| `KIND_APP`, `KIND_LOADER` | takes it | refuses it (END `Invalid`): figOS runs neither |
| `KIND_WASM` | refuses it: stubs before this kind answer `Kind` at END, and a stub built without `figos` takes it into no slot | takes it into `WASM_SLOT` |

- Only a stub built with the `figos` feature of `wp2-stub` (and so of `wp2-core`) takes `KIND_WASM` (`pkg.rs`
  `check_slot`). The same feature makes it refuse the app slots and the loader's.
- The same feature lets the stub answer INFO of `SHELL_SLOT` (0xFC), and INFO, BEGIN and DELETE of `WASM_SLOT`
  (`proto.rs`). Every other stub answers `BadRequest` for those slots.
- `wp2apps install` checks before BEGIN: a `KIND_SHELL` header in INFO of `SHELL_SLOT` means the watch runs figOS.

## On the watch

1. BEGIN, DATA and END for `WASM_SLOT` (0xFB) write `/NAND:/wp2apps/W.tmp`.
2. END checks it as any package (CRC, header, `check_slot`) and renames it to `W.pkg`.
3. The stub puts `pkg` in the host inbox for the running shell (`ble.rs` `end`).
4. figOS reads `pkg` as a console line, installs the module from `W.pkg` (figOS `boards/wp2/board.c`) and deletes
   the file. figOS also looks for `W.pkg` when it starts, so a package that came while it wasn't running is
   installed then.

The stub's END answers once the file is kept, before figOS installs it. figOS reports the outcome on its console as
`@APP installed ID` or `@APP not installed: WHY`, sent to the host when one listens. With nothing installed, the
outcome is gone: the app doesn't appear in figOS's list, and the next install replaces `W.pkg`.
