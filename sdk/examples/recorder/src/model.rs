//! The pure part: the list of clips, and sound going into and out of its stored form (IMA ADPCM, 8 kHz mono).

use cmf_wp2_app::adpcm::State;

pub const CLIPS: usize = 8;
/// Stored bytes a second: two 4-bit samples a byte at 8 kHz.
pub const RATE: usize = 4000;
/// The longest clip: one minute.
pub const MAX_LEN: usize = 60 * RATE;
pub const VOLUME_MAX: u8 = 10;
const ENTRY: usize = 12;
pub const INDEX_LEN: usize = 1 + CLIPS * ENTRY;

/// A stored clip; `len` 0 = the place is free. `seq` counts up with every recording.
#[derive(Clone, Copy, Default, PartialEq, Debug)]
pub struct Clip {
    pub len: u32,
    pub seq: u32,
    pub month: u8,
    pub day: u8,
    pub hour: u8,
    pub minute: u8,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub struct Index {
    pub clips: [Clip; CLIPS],
    pub volume: u8,
}

impl Index {
    pub const fn new() -> Index {
        Index { clips: [Clip { len: 0, seq: 0, month: 0, day: 0, hour: 0, minute: 0 }; CLIPS], volume: VOLUME_MAX }
    }

    pub fn to_bytes(&self) -> [u8; INDEX_LEN] {
        let mut out = [0; INDEX_LEN];
        out[0] = self.volume;
        for (c, e) in self.clips.iter().zip(out[1..].chunks_exact_mut(ENTRY)) {
            e[..4].copy_from_slice(&c.len.to_le_bytes());
            e[4..8].copy_from_slice(&c.seq.to_le_bytes());
            e[8..].copy_from_slice(&[c.month, c.day, c.hour, c.minute]);
        }
        out
    }

    /// Anything else than a stored index (nothing stored yet) gives an empty one.
    pub fn from_bytes(b: &[u8]) -> Index {
        let mut index = Index::new();
        if b.len() != INDEX_LEN {
            return index;
        }
        index.volume = b[0].min(VOLUME_MAX);
        for (c, e) in index.clips.iter_mut().zip(b[1..].chunks_exact(ENTRY)) {
            *c = Clip {
                len: u32::from_le_bytes([e[0], e[1], e[2], e[3]]).min(MAX_LEN as u32),
                seq: u32::from_le_bytes([e[4], e[5], e[6], e[7]]),
                month: e[8],
                day: e[9],
                hour: e[10],
                minute: e[11],
            };
        }
        index
    }

    pub fn free(&self) -> Option<usize> {
        self.clips.iter().position(|c| c.len == 0)
    }

    pub fn next_seq(&self) -> u32 {
        self.clips.iter().map(|c| c.seq).max().unwrap_or(0).wrapping_add(1)
    }

    /// The places that hold a clip, newest first: (places, how many).
    pub fn newest_first(&self) -> ([usize; CLIPS], usize) {
        let mut out = [0; CLIPS];
        let mut n = 0;
        for i in (0..CLIPS).filter(|&i| self.clips[i].len > 0) {
            out[n] = i;
            n += 1;
        }
        out[..n].sort_unstable_by_key(|&i| u32::MAX - self.clips[i].seq);
        (out, n)
    }
}

pub fn file_name(slot: usize) -> &'static str {
    ["clip0", "clip1", "clip2", "clip3", "clip4", "clip5", "clip6", "clip7"][slot]
}

/// A short text without a heap.
pub struct Text {
    buf: [u8; 32],
    len: usize,
}

impl Text {
    pub fn new() -> Text {
        Text { buf: [0; 32], len: 0 }
    }

    pub fn str(mut self, s: &str) -> Text {
        let n = s.len().min(self.buf.len() - self.len);
        self.buf[self.len..self.len + n].copy_from_slice(&s.as_bytes()[..n]);
        self.len += n;
        self
    }

    /// `n` with at least `width` digits.
    pub fn num(mut self, n: u32, width: usize) -> Text {
        let mut digits = [b'0'; 10];
        let (mut v, mut used) = (n, 0);
        while v > 0 || used < width.max(1) {
            digits[9 - used] = b'0' + (v % 10) as u8;
            v /= 10;
            used += 1;
        }
        self = self.str(core::str::from_utf8(&digits[10 - used..]).unwrap_or(""));
        self
    }

    /// The length of `bytes` of sound as m:ss.
    pub fn time(self, bytes: usize) -> Text {
        let s = (bytes / RATE) as u32;
        self.num(s / 60, 1).str(":").num(s % 60, 2)
    }

    pub fn get(&self) -> &str {
        core::str::from_utf8(&self.buf[..self.len]).unwrap_or("")
    }
}

/// "23 Dec 14:05"
pub fn title(c: &Clip) -> Text {
    const MONTHS: [&str; 12] = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    match MONTHS.get(usize::from(c.month).wrapping_sub(1)) {
        Some(m) => Text::new().num(c.day.into(), 1).str(" ").str(m).str(" ").num(c.hour.into(), 2).str(":")
            .num(c.minute.into(), 2),
        None => Text::new().str("Clip ").num(c.seq, 1), // the clock was not set
    }
}

/// Packs samples into the buffer as they come from the mic.
pub struct Encoder {
    state: State,
    half: Option<u8>,
    pub len: usize,
}

impl Encoder {
    pub fn new() -> Encoder {
        Encoder { state: State::default(), half: None, len: 0 }
    }

    /// A sample past the end of `out` is dropped.
    pub fn push(&mut self, sample: i16, out: &mut [u8]) {
        if self.len >= out.len() {
            return;
        }
        let code = self.state.encode(sample);
        match self.half.take() {
            None => self.half = Some(code),
            Some(low) => {
                out[self.len] = low | code << 4;
                self.len += 1;
            }
        }
    }
}

/// Unpacks a clip a piece at a time, at a volume of 0..=10. The watch's own volume is all or nothing on real
/// hardware (docs/speaker-tuning.md), so the samples are scaled here, squared for even steps.
pub struct Decoder {
    state: State,
    pub at: usize,
}

impl Decoder {
    pub fn new() -> Decoder {
        Decoder { state: State::default(), at: 0 }
    }

    /// Fills `out` (a multiple of 4 bytes) with 16-bit samples; the bytes written, 0 at the end.
    pub fn next(&mut self, clip: &[u8], volume: u8, out: &mut [u8]) -> usize {
        let v = i32::from(volume.min(VOLUME_MAX));
        let mut n = 0;
        while n + 4 <= out.len() && self.at < clip.len() {
            let byte = clip[self.at];
            for code in [byte & 0xF, byte >> 4] {
                let s = (i32::from(self.state.decode(code)) * v * v / 100) as i16;
                out[n..n + 2].copy_from_slice(&s.to_le_bytes());
                n += 2;
            }
            self.at += 1;
        }
        n
    }
}

#[cfg(test)]
mod tests {
    extern crate std;
    use super::*;

    #[test]
    fn the_index_survives_storing() {
        let mut index = Index::new();
        index.volume = 7;
        index.clips[3] = Clip { len: 8000, seq: 2, month: 12, day: 23, hour: 14, minute: 5 };
        assert_eq!(Index::from_bytes(&index.to_bytes()), index);
        assert_eq!(Index::from_bytes(&[]), Index::new());
    }

    #[test]
    fn newest_first_and_free_places() {
        let mut index = Index::new();
        index.clips[0] = Clip { len: 1, seq: 1, ..Clip::default() };
        index.clips[2] = Clip { len: 1, seq: 5, ..Clip::default() };
        let (order, n) = index.newest_first();
        assert_eq!(&order[..n], &[2, 0]);
        assert_eq!((index.free(), index.next_seq()), (Some(1), 6));
        index.clips.iter_mut().for_each(|c| c.len = 1);
        assert_eq!(index.free(), None);
    }

    #[test]
    fn texts() {
        let c = Clip { len: 1, seq: 4, month: 12, day: 3, hour: 9, minute: 5 };
        assert_eq!(title(&c).get(), "3 Dec 09:05");
        assert_eq!(title(&Clip { month: 0, ..c }).get(), "Clip 4");
        assert_eq!(Text::new().time(0).get(), "0:00");
        assert_eq!(Text::new().time(MAX_LEN).get(), "1:00");
        assert_eq!(Text::new().str("Volume ").num(10, 1).get(), "Volume 10");
    }

    #[test]
    fn sound_comes_back_and_the_volume_scales_it() {
        let sound: std::vec::Vec<i16> = (0..800).map(|i| ((i as f32 * 0.2).sin() * 9000.0) as i16).collect();
        let mut stored = [0u8; 400];
        let mut enc = Encoder::new();
        sound.iter().for_each(|&s| enc.push(s, &mut stored));
        assert_eq!(enc.len, 400);
        enc.push(1, &mut stored); // full: dropped
        assert_eq!(enc.len, 400);
        let play = |volume| {
            let (mut dec, mut out, mut all) = (Decoder::new(), [0u8; 64], std::vec::Vec::new());
            loop {
                let n = dec.next(&stored, volume, &mut out);
                if n == 0 {
                    return all;
                }
                all.extend(out[..n].chunks_exact(2).map(|c| i16::from_le_bytes([c[0], c[1]])));
            }
        };
        let full = play(10);
        assert_eq!(full.len(), 800);
        assert!(sound.iter().zip(&full).skip(50).all(|(&a, &b)| (i32::from(a) - i32::from(b)).abs() < 1500));
        assert!(play(5).iter().zip(&full).all(|(&h, &f)| h == (i32::from(f) * 25 / 100) as i16));
        assert!(play(0).iter().all(|&s| s == 0));
    }
}
