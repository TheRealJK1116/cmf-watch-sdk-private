//! The dial, drawn as a pure function of [`Data`] onto any [`Surface`], so the host can render and test it.

use cmf_wp2_ui::color::{BLACK, Rgb, WHITE};
use cmf_wp2_ui::draw::{arc, disc, line};
use cmf_wp2_ui::geom::polar;
use cmf_wp2_ui::{C, SIZE, Surface};

use crate::glyphs::{BIG, HEART, KCAL, MID, SMALL};

pub struct Glyph {
    pub ch: u8,
    pub w: u8,
    pub a: &'static [u8],
}

pub struct Font {
    pub h: u8,
    pub track: i8,
    pub glyphs: &'static [Glyph],
}

pub struct Bitmap {
    pub w: u8,
    pub h: u8,
    pub a: &'static [u8],
}

/// What the dial shows. `None` = not known (drawn as dashes or an empty track).
#[derive(Clone, Copy, Debug, Default)]
pub struct Data {
    pub hour: u8,
    pub minute: u8,
    /// `None` hides the second hand.
    pub second: Option<u8>,
    /// 0 = Sunday.
    pub weekday: u8,
    pub battery: Option<u8>,
    pub steps: Option<u32>,
    /// Burned today and the goal.
    pub kcal: Option<(u32, u32)>,
    pub heart: Option<u8>,
    /// The always-on face: the time and hands only, in grey.
    pub ambient: bool,
}

const INK: Rgb = Rgb(255, 224, 216);
const WELL: Rgb = Rgb(70, 21, 17);
const TICK: Rgb = Rgb(205, 58, 32);
const TRACK: Rgb = Rgb(82, 0, 18);
const RIM: Rgb = Rgb(96, 12, 10);
const ORANGE: Rgb = Rgb(255, 88, 0);
const GREY: Rgb = Rgb(130, 130, 130);
const DAYS: [&str; 7] = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"];
/// Calorie segments, 12 degrees each: the goal is the arc from 2 o'clock to 6 o'clock.
pub const SEGMENTS: u32 = 10;
/// Segments that only continue the track from 6 to 8 o'clock, never lit.
const TRAIL: u32 = 5;

/// Clock degrees (0 = 12 o'clock, clockwise) to the kit's turns (0 = 3 o'clock).
fn turn(deg: i32) -> u16 {
    (((deg - 90).rem_euclid(360) * 65536) / 360) as u16
}

fn sweep(deg: u32) -> u32 {
    deg * 65536 / 360
}

fn mix(a: Rgb, b: Rgb, k: u32, of: u32) -> Rgb {
    let m = |x: u8, y: u8| ((u32::from(x) * (of - k) + u32::from(y) * k) / of) as u8;
    Rgb(m(a.0, b.0), m(a.1, b.1), m(a.2, b.2))
}

/// Coverage bitmap at (x, y), blended from `bg` to `fg`; equal neighbours go out as one rect.
fn mask(s: &mut impl Surface, x: i32, y: i32, w: u8, h: u8, a: &[u8], fg: Rgb, bg: Rgb) {
    let at = |i: usize| if i % 2 == 0 { a[i / 2] >> 4 } else { a[i / 2] & 15 };
    let w = usize::from(w);
    for row in 0..usize::from(h) {
        let mut col = 0;
        while col < w {
            let v = at(row * w + col);
            let start = col;
            while col < w && at(row * w + col) == v {
                col += 1;
            }
            if v > 0 {
                let c = mix(bg, fg, u32::from(v), 15);
                s.rect(x + start as i32, y + row as i32, (col - start) as i32, 1, c.rgb565());
            }
        }
    }
}

fn glyph(font: &Font, ch: u8) -> Option<&'static Glyph> {
    font.glyphs.iter().find(|g| g.ch == ch)
}

fn width(font: &Font, text: &[u8]) -> i32 {
    let w: i32 = text.iter().filter_map(|&c| glyph(font, c)).map(|g| i32::from(g.w) + i32::from(font.track)).sum();
    w - i32::from(font.track)
}

/// `text` centred on (cx, cy).
fn label(s: &mut impl Surface, font: &Font, cx: i32, cy: i32, text: &[u8], fg: Rgb, bg: Rgb) {
    let (mut x, y) = (cx - width(font, text) / 2, cy - i32::from(font.h) / 2);
    for g in text.iter().filter_map(|&c| glyph(font, c)) {
        mask(s, x, y, g.w, font.h, g.a, fg, bg);
        x += i32::from(g.w) + i32::from(font.track);
    }
}

/// The decimal digits of `v` into `buf`.
fn number(buf: &mut [u8; 12], v: u32) -> &[u8] {
    let (mut i, mut v) = (buf.len(), v);
    loop {
        i -= 1;
        buf[i] = b'0' + (v % 10) as u8;
        v /= 10;
        if v == 0 {
            return &buf[i..];
        }
    }
}

/// Segments of the calorie arc that are lit: any burned calories light one, the goal lights all.
pub fn lit(kcal: u32, goal: u32) -> u32 {
    if goal == 0 {
        return 0;
    }
    (kcal.min(goal) as u64 * u64::from(SEGMENTS)).div_ceil(u64::from(goal)) as u32
}

/// A hand at `deg`: a thin stem from the centre (and `tail` behind it), `w` wide from `stem` out to `len`.
fn hand(s: &mut impl Surface, deg: i32, len: i32, w: i32, tail: i32, c: Rgb) {
    const STEM: i32 = 22;
    let a = turn(deg);
    let (x0, y0) = polar(STEM, a);
    let (x1, y1) = polar(len, a);
    let (bx, by) = polar(tail, a.wrapping_add(32768));
    line(s, bx, by, x0, y0, w.min(6), c, BLACK);
    line(s, x0, y0, x1, y1, w, c, BLACK);
}

fn time(s: &mut impl Surface, d: &Data, ink: Rgb) {
    let t = [b'0' + d.hour / 10 % 10, b'0' + d.hour % 10, b':', b'0' + d.minute / 10 % 10, b'0' + d.minute % 10];
    label(s, &BIG, C, 117, &t, ink, BLACK);
    label(s, &SMALL, C, 157, DAYS[usize::from(d.weekday % 7)].as_bytes(), ink, BLACK);
}

fn ticks(s: &mut impl Surface) {
    // 8 o'clock over the top to 2 o'clock
    for deg in (240..=420).step_by(6) {
        let (x0, y0) = polar(182, turn(deg));
        let (x1, y1) = polar(212, turn(deg));
        line(s, x0, y0, x1, y1, 3, TICK, BLACK);
    }
    for deg in [240, 300, 0, 60] {
        let (x, y) = polar(224, turn(deg));
        s.rect(x - 4, y - 4, 8, 8, TICK.rgb565());
    }
}

fn calories(s: &mut impl Surface, kcal: Option<(u32, u32)>) {
    let on = kcal.map_or(0, |(k, g)| lit(k, g));
    // the thin outer line, broken where the word sits
    for (from, to) in [(60, 137), (163, 240)] {
        arc(s, C, C, 224, 226, turn(from), sweep((to - from) as u32), RIM, None, BLACK);
    }
    for deg in [60, 240] {
        let (x, y) = polar(224, turn(deg));
        s.rect(x - 4, y - 4, 8, 8, TICK.rgb565());
    }
    for i in 0..SEGMENTS + TRAIL {
        let c = if i < on { mix(Rgb(255, 112, 0), Rgb(255, 22, 0), i, SEGMENTS - 1) } else { TRACK };
        arc(s, C, C, 187, 214, turn(60 + 12 * i as i32 + 1), sweep(10), c, None, BLACK);
    }
    let (x, y) = polar(225, turn(150));
    mask(s, x - i32::from(KCAL.w) / 2, y - i32::from(KCAL.h) / 2, KCAL.w, KCAL.h, KCAL.a, TICK, BLACK);
}

fn complications(s: &mut impl Surface, d: &Data) {
    let mut buf = [0; 12];
    // heart rate, left
    let x = C - 97;
    disc(s, x, C, 61, WELL, BLACK);
    mask(s, x - i32::from(HEART.w) / 2, C - 37, HEART.w, HEART.h, HEART.a, INK, WELL);
    let bpm = match d.heart {
        Some(v) => number(&mut buf, u32::from(v)),
        None => b"--",
    };
    label(s, &MID, x, C + 18, bpm, INK, WELL);

    // battery, right: a ring open at the bottom
    let x = C + 97;
    let pct = u32::from(d.battery.unwrap_or(0).min(100));
    arc(s, x, C, 43, 61, turn(225), sweep(270), WELL, None, BLACK);
    if pct > 0 {
        arc(s, x, C, 43, 61, turn(225), sweep(270) * pct / 100, ORANGE, None, BLACK);
    }
    let mut text = [b'-'; 4];
    let mut n = 2;
    if d.battery.is_some() {
        let digits = number(&mut buf, pct);
        n = digits.len();
        text[..n].copy_from_slice(digits);
    }
    text[n] = b'%';
    label(s, &MID, x, C + 2, &text[..=n], INK, BLACK);
    label(s, &SMALL, x, C + 49, b"BATT", INK, BLACK);

    // steps, bottom
    let y = C + 104;
    disc(s, C, y, 61, WELL, BLACK);
    let steps = match d.steps {
        Some(v) => number(&mut buf, v.min(99_999)),
        None => b"--",
    };
    label(s, &MID, C, y - 8, steps, INK, WELL);
    label(s, &SMALL, C, y + 24, b"STEPS", INK, WELL);
}

pub fn draw(s: &mut impl Surface, d: &Data) {
    s.rect(0, 0, SIZE, SIZE, BLACK.rgb565());
    let hour = i32::from(d.hour % 12) * 30 + i32::from(d.minute) / 2;
    let minute = i32::from(d.minute) * 6;
    if d.ambient {
        time(s, d, GREY);
        hand(s, hour, 100, 8, 38, GREY);
        hand(s, minute, 174, 5, 0, GREY);
        return;
    }
    ticks(s);
    calories(s, d.kcal);
    complications(s, d);
    time(s, d, INK);
    hand(s, hour, 100, 14, 38, WHITE);
    hand(s, minute, 174, 9, 0, WHITE);
    if let Some(sec) = d.second {
        let a = turn(i32::from(sec) * 6);
        let (x0, y0) = polar(38, a.wrapping_add(32768));
        let (x1, y1) = polar(228, a);
        line(s, x0, y0, x1, y1, 3, ORANGE, BLACK);
    }
    disc(s, C, C, 9, ORANGE, BLACK);
    disc(s, C, C, 3, BLACK, ORANGE);
}

#[cfg(test)]
mod tests {
    use super::*;
    use cmf_wp2_ui::Fb;
    use std::vec;

    fn sample() -> Data {
        Data { hour: 10, minute: 10, second: Some(30), weekday: 2, battery: Some(80), steps: Some(6543),
               kcal: Some((400, 600)), heart: Some(98), ambient: false }
    }

    #[test]
    fn calorie_segments() {
        assert_eq!(lit(0, 500), 0);
        assert_eq!(lit(1, 500), 1);
        assert_eq!(lit(250, 500), 5);
        assert_eq!(lit(500, 500), SEGMENTS);
        assert_eq!(lit(u32::MAX, 500), SEGMENTS);
        assert_eq!(lit(100, 0), 0);
    }

    #[test]
    fn digits() {
        let mut b = [0; 12];
        assert_eq!(number(&mut b, 0), b"0");
        assert_eq!(number(&mut b, 4_294_967_295), b"4294967295");
    }

    /// Draws every extreme without a panic; with `FACE_PREVIEW=<dir>` also writes the frames as PPM pictures.
    #[test]
    fn renders() {
        let mut px = vec![0u16; 466 * 466];
        let extremes = Data { hour: 23, minute: 59, second: Some(59), weekday: 6, battery: Some(100),
                              steps: Some(u32::MAX), kcal: Some((u32::MAX, 1)), heart: Some(255), ambient: false };
        let frames = [("face", sample()), ("unknown", Data::default()), ("full", extremes),
                      ("ambient", Data { ambient: true, second: None, ..sample() })];
        for (name, d) in frames {
            draw(&mut Fb::new(&mut px), &d);
            assert!(px.iter().any(|&p| p != 0));
            if let Ok(dir) = std::env::var("FACE_PREVIEW") {
                let mut out = std::format!("P6 466 466 255\n").into_bytes();
                for &p in &px {
                    let c = Rgb::from565(p);
                    out.extend([c.0, c.1, c.2]);
                }
                std::fs::write(std::format!("{dir}/{name}.ppm"), out).unwrap();
            }
        }
    }
}
