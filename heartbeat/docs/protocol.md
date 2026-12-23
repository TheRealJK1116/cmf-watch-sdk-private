# HB1: messages between the desktop and `fmc-heartbeat`

These are ordinary FMC app messages (`docs/abi-1.1.md`). The frames around them are unchanged.
Integers are little-endian.

## Computer → watch (`MSG` 0x90A5, slot `0xFF`)

| Bytes | Field |
|---|---|
| 0 | `0x48` ('H') |
| 1 | version, `1` |
| 2 | type: `1` LEASE, `2` STOP |
| 3..6 | epoch: random u32, new for every connection |
| 7 | LEASE only: seconds the sensor stays on after this message (1..120) |

LEASE is sent on connect and every 5 s. STOP is sent on a clean shutdown.

## Watch → computer (`EVENT` 0xB0A6)

18 bytes after the FMC `seq`/`slot` bytes:

| Bytes | Field |
|---|---|
| 0 | `0x48` |
| 1 | version, `1` |
| 2 | type `0x81` REPORT |
| 3..6 | epoch of the last LEASE (0 before the first) |
| 7..8 | sequence, wraps; a gap means a lost message |
| 9..12 | watch clock, ms (`Api::now`) |
| 13 | state: 0 idle, 1 measuring, 2 sensor unsupported, 3 stopped on the watch, 4 app closing |
| 14 | flags: bit 0 worn |
| 15 | bpm, 0 = no reading |
| 16 | battery percent, 255 = unknown |
| 17 | 0 |

A REPORT is sent for every `HEART` event (about 1 Hz) and on every state change. The computer
ignores any other epoch. It estimates a sample's wall-clock time from the watch clock and the
smallest observed delivery delay, so a message that waited in a queue keeps its old timestamp.

The same test vectors are asserted by the Rust app and the Kotlin `protocol` module:

```
LEASE epoch=0x11223344 seconds=20       48 01 01 44 33 22 11 14
STOP  epoch=0x11223344                  48 01 02 44 33 22 11
REPORT epoch=0x11223344 seq=7 ms=123456 state=1 flags=1 bpm=82 battery=90
                                        48 01 81 44 33 22 11 07 00 40 e2 01 00 01 01 52 5a 00
```
