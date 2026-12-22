//! Emoji pack (docs/emoji.md): a font in the stock `emoji28.font` format that the stub takes into `EMOJI_SLOT`
//! and the stock text font then draws its emoji from. The stock reader trusts the file and the font opens at every
//! boot, so a bad pack would take the watch down at each start: every rule here guards the stock reader.
//!
//! ```text
//! header  u32 0, u32 count, 8 zero bytes
//! index   count x {u32 code point, u16 w, u16 h, u32 offset from the file start, u16 advance, u16 y}, ascending
//! pixels  w * h * 3 bytes per glyph, each `alpha << 18 | red << 12 | green << 6 | blue` (6 bits each), LE
//! ```

pub const HEAD: u32 = 16;
pub const ENTRY: u32 = 16;
/// Every glyph is 30 x 30, as the stock ones: the reader sizes its cache slots from the glyphs' sizes with a
/// heuristic that a bigger one could overflow.
pub const SIDE: u16 = 30;
pub const GLYPH: u32 = SIDE as u32 * SIDE as u32 * 3;
/// The index sits in RAM (16 B per glyph) from a small stock heap; 1024 is 16 KiB.
pub const MAX_COUNT: u32 = 1024;
pub const MAX_SIZE: u32 = HEAD + MAX_COUNT * (ENTRY + GLYPH);

/// Checks a pack as it streams by: `feed` the bytes after the header in order, in chunks that are whole entries
/// (multiples of ENTRY; the last may be short), then `ok`.
pub struct Check {
    size: u32,
    index_end: u32,
    off: u32,
    prev: u32,
    ok: bool,
}

impl Check {
    /// From the 16-byte header and the file's size.
    pub fn new(head: &[u8; HEAD as usize], size: u32) -> Check {
        let word = |i: usize| u32::from_le_bytes(head[i..i + 4].try_into().unwrap());
        let count = word(4);
        let ok = word(0) == 0
            && word(8) == 0
            && word(12) == 0
            && (1..=MAX_COUNT).contains(&count)
            && size <= MAX_SIZE
            && size >= HEAD + count * (ENTRY + GLYPH);
        Check { size, index_end: HEAD + count.min(MAX_COUNT) * ENTRY, off: HEAD, prev: 0, ok }
    }

    pub fn feed(&mut self, chunk: &[u8]) {
        let mut at = 0;
        while self.ok && self.off < self.index_end && at < chunk.len() {
            // an entry across chunks: the caller broke the contract
            self.ok = chunk.get(at..at + ENTRY as usize).is_some_and(|e| self.entry(e));
            at += ENTRY as usize;
            self.off += ENTRY;
        }
        self.off = self.off.saturating_add(chunk.len().saturating_sub(at) as u32);
    }

    fn entry(&mut self, e: &[u8]) -> bool {
        let cp = u32::from_le_bytes(e[0..4].try_into().unwrap());
        let w = u16::from_le_bytes(e[4..6].try_into().unwrap());
        let h = u16::from_le_bytes(e[6..8].try_into().unwrap());
        let offset = u32::from_le_bytes(e[8..12].try_into().unwrap());
        let good = cp > self.prev
            && cp <= 0x10FFFF
            && w == SIDE
            && h == SIDE
            && offset >= self.index_end
            && offset.checked_add(GLYPH).is_some_and(|end| end <= self.size);
        self.prev = cp;
        good
    }

    /// The whole file went by and every rule held.
    pub fn ok(&self) -> bool {
        self.ok && self.off == self.size
    }
}

/// A font built into the firmware (docs/emoji.md, "Built in"): the stub serves it to the stock reader as a file,
/// read from flash. The header and index are as in a pack; the pixels are run-length coded, so twice the emoji fit.
///
/// ```text
/// "WP2E", u32 size (the font as a file), u32 head (its header and index: 16 + count * 16), u32 rom (these bytes)
/// head    the font's header and index; glyph i's pixels at head + i * GLYPH
/// starts  (count + 1) x u32, each glyph's runs from the start of the runs
/// runs    {u8 n, 3-byte pixel}: n pixels alike
/// ```
pub struct Rom<'a> {
    size: u32,
    head: &'a [u8],
    starts: &'a [u8],
    runs: &'a [u8],
}

pub const ROM_MAGIC: [u8; 4] = *b"WP2E";
pub const ROM_HEAD: usize = 16;

impl<'a> Rom<'a> {
    /// The bytes a ROM takes, from its first ROM_HEAD; None when it is not one.
    pub fn len(first: &[u8; ROM_HEAD]) -> Option<usize> {
        let word = |i: usize| u32::from_le_bytes(first[i..i + 4].try_into().unwrap());
        (first[..4] == ROM_MAGIC).then(|| word(12) as usize)
    }

    pub fn parse(rom: &'a [u8]) -> Option<Rom<'a>> {
        let word = |i: usize| rom.get(i..i + 4).map(|w| u32::from_le_bytes(w.try_into().unwrap()));
        if rom.get(..4)? != ROM_MAGIC || word(12)? as usize != rom.len() {
            return None;
        }
        let (size, head) = (word(4)?, word(8)? as usize);
        let count = head.checked_sub(HEAD as usize)? / ENTRY as usize;
        let head_end = ROM_HEAD.checked_add(head)?;
        let starts_end = head_end.checked_add((count + 1) * 4)?;
        Some(Rom {
            size,
            head: rom.get(ROM_HEAD..head_end)?,
            starts: rom.get(head_end..starts_end)?,
            runs: rom.get(starts_end..)?,
        })
    }

    pub fn size(&self) -> u32 {
        self.size
    }

    /// Reads the font file from `pos` into `out`, as a file read would; returns the bytes read (0 at the end).
    pub fn read(&self, pos: u32, out: &mut [u8]) -> usize {
        let (mut pos, mut n) = (pos as usize, 0);
        while n < out.len() && pos < self.size as usize {
            let step = if pos < self.head.len() {
                let k = (self.head.len() - pos).min(out.len() - n);
                out[n..n + k].copy_from_slice(&self.head[pos..pos + k]);
                k
            } else {
                let rel = pos - self.head.len();
                self.glyph(rel / GLYPH as usize, rel % GLYPH as usize, &mut out[n..])
            };
            pos += step;
            n += step;
        }
        n
    }

    /// Glyph `g`'s pixels from byte `skip` on, into `out` up to the glyph's end; returns the bytes written. Runs
    /// that fall short of a glyph (a bad ROM) read as clear pixels.
    fn glyph(&self, g: usize, skip: usize, out: &mut [u8]) -> usize {
        let take = out.len().min(GLYPH as usize - skip);
        let start = |i: usize| self.starts.get(i * 4..i * 4 + 4).map(|w| u32::from_le_bytes(w.try_into().unwrap()));
        let runs = match (start(g), start(g + 1)) {
            (Some(a), Some(b)) => self.runs.get(a as usize..b as usize).unwrap_or(&[]),
            _ => &[],
        };
        out[..take].fill(0);
        let (mut at, end) = (0usize, skip + take);
        for run in runs.chunks_exact(4) {
            let len = run[0] as usize * 3;
            for i in at.max(skip)..(at + len).min(end) {
                out[i - skip] = run[1 + (i - at) % 3];
            }
            at += len;
            if at >= end {
                break;
            }
        }
        take
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pack(cps: &[u32]) -> Vec<u8> {
        let n = cps.len() as u32;
        let mut out = Vec::new();
        out.extend(0u32.to_le_bytes());
        out.extend(n.to_le_bytes());
        out.extend([0; 8]);
        for (i, cp) in cps.iter().enumerate() {
            out.extend(cp.to_le_bytes());
            out.extend(SIDE.to_le_bytes());
            out.extend(SIDE.to_le_bytes());
            out.extend((HEAD + n * ENTRY + i as u32 * GLYPH).to_le_bytes());
            out.extend(33u16.to_le_bytes());
            out.extend(7u16.to_le_bytes());
        }
        out.resize((HEAD + n * (ENTRY + GLYPH)) as usize, 0xAB);
        out
    }

    fn check(data: &[u8], chunk: usize) -> bool {
        let mut c = Check::new(data[..16].try_into().unwrap(), data.len() as u32);
        for part in data[16..].chunks(chunk) {
            c.feed(part);
        }
        c.ok()
    }

    #[test]
    fn takes_a_good_pack_in_any_whole_entry_chunking() {
        let data = pack(&[0x1F308, 0x1F339, 0x1F600]);
        for chunk in [16, 32, 0x200, 1 << 20] {
            assert!(check(&data, chunk), "chunk {chunk}");
        }
    }

    #[test]
    fn refuses_what_would_hurt_the_stock_reader() {
        let good = pack(&[0x1F308, 0x1F339]);
        let mut bad = Vec::new();
        let mut set = |at: usize, bytes: &[u8]| {
            let mut d = good.clone();
            d[at..at + bytes.len()].copy_from_slice(bytes);
            bad.push(d);
        };
        set(0, &[1]); // header word 0
        set(4, &0u32.to_le_bytes()); // no glyphs
        set(4, &3u32.to_le_bytes()); // more glyphs than the file holds
        set(16 + 4, &31u16.to_le_bytes()); // width
        set(16 + 6, &29u16.to_le_bytes()); // height
        set(16 + 8, &0u32.to_le_bytes()); // pixels inside the index
        set(32 + 8, &(good.len() as u32 - GLYPH + 1).to_le_bytes()); // pixels past the end
        set(32 + 8, &u32::MAX.to_le_bytes()); // offset overflow
        set(32, &0x1F308u32.to_le_bytes()); // not ascending
        set(16, &0x110000u32.to_le_bytes()); // not a code point
        for (i, d) in bad.iter().enumerate() {
            assert!(!check(d, 0x200), "case {i}");
        }
        assert!(!check(&good[..good.len() - 1], 0x200), "short file");
        let mut long = good.clone();
        long.push(0);
        assert!(check(&long, 0x200), "trailing bytes are harmless");
    }

    // the encoder as wp2apps.emoji.rom writes it
    fn rom(font: &[u8]) -> Vec<u8> {
        let count = u32::from_le_bytes(font[4..8].try_into().unwrap()) as usize;
        let head = 16 + count * 16;
        let (mut starts, mut runs) = (Vec::new(), Vec::new());
        for g in font[head..].chunks(GLYPH as usize) {
            starts.extend((runs.len() as u32).to_le_bytes());
            let px: Vec<&[u8]> = g.chunks(3).collect();
            let mut i = 0;
            while i < px.len() {
                let mut n = 1;
                while i + n < px.len() && n < 255 && px[i + n] == px[i] {
                    n += 1;
                }
                runs.push(n as u8);
                runs.extend(px[i]);
                i += n;
            }
        }
        starts.extend((runs.len() as u32).to_le_bytes());
        let mut out = ROM_MAGIC.to_vec();
        out.extend((font.len() as u32).to_le_bytes());
        out.extend((head as u32).to_le_bytes());
        out.extend(((16 + head + starts.len() + runs.len()) as u32).to_le_bytes());
        out.extend(&font[..head]);
        out.extend(starts);
        out.extend(runs);
        out
    }

    #[test]
    fn rom_reads_as_the_font_at_any_position_and_length() {
        let mut font = pack(&[0x1F308, 0x1F339, 0x1F600]);
        let start = 16 + 3 * 16;
        for (i, b) in font[start..].iter_mut().enumerate() {
            *b = if i % 900 < 300 { 0 } else { (i / 7 % 5) as u8 }; // clear rows, then short runs
        }
        let data = rom(&font);
        assert!(data.len() < font.len());
        let r = Rom::parse(&data).unwrap();
        assert_eq!(Rom::len(data[..16].try_into().unwrap()), Some(data.len()));
        for pos in [0, 5, 16, start - 3, start, start + 1, start + 2699, start + 2700, font.len() - 1] {
            for len in [1, 3, 16, 2700, 9000] {
                let mut out = vec![0xEE; len];
                let n = r.read(pos as u32, &mut out);
                let want = &font[pos..(pos + len).min(font.len())];
                assert_eq!(&out[..n], want, "pos {pos} len {len}");
            }
        }
        assert_eq!(r.read(font.len() as u32, &mut [0; 4]), 0);
    }

    #[test]
    fn rom_refuses_what_is_not_one_and_reads_bad_runs_as_clear() {
        let data = rom(&pack(&[0x1F308]));
        assert!(Rom::parse(&data[..data.len() - 1]).is_none());
        assert!(Rom::parse(b"WP2X").is_none());
        let mut short = data.clone();
        let runs_at = 16 + 32 + 8;
        short.truncate(runs_at + 4); // one run of the glyph's 900 pixels kept
        let len = short.len() as u32;
        short[12..16].copy_from_slice(&len.to_le_bytes());
        let r = Rom::parse(&short).unwrap();
        let mut out = vec![0xEE; GLYPH as usize];
        assert_eq!(r.read(32, &mut out), GLYPH as usize);
    }

    #[test]
    fn refuses_a_count_over_the_limit_and_a_split_entry() {
        let mut head: [u8; 16] = pack(&[0x1F308])[..16].try_into().unwrap();
        head[4..8].copy_from_slice(&(MAX_COUNT + 1).to_le_bytes());
        assert!(!Check::new(&head, MAX_SIZE).ok());
        let data = pack(&[0x1F308, 0x1F339]);
        assert!(!check(&data, 24));
    }
}
