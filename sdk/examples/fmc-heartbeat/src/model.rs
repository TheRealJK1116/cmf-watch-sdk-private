//! The watch side of HB1 (heartbeat/docs/protocol.md): the lease the computer holds, what the sensor should do and
//! the report to send. Pure, so it is tested on the host. Times are `Api::now` milliseconds, which wrap.

pub const MAGIC: u8 = b'H';
pub const VERSION: u8 = 1;
pub const LEASE: u8 = 1;
pub const STOP: u8 = 2;
pub const REPORT: u8 = 0x81;
pub const REPORT_LEN: usize = 18;

/// After launch the sensor runs this long without a computer: the loader only starts it while the panel is lit.
pub const GRACE_MS: u32 = 60_000;
/// No HEART event this long after asking: the loader has not started the sensor (the panel is dark).
pub const WAKE_MS: u32 = 3_000;
/// The screen is held at most this long for the first reading.
pub const HOLD_MS: u32 = 20_000;
/// The picture goes black this long after launch or the last tap, until tapped. The screen stays held and the
/// sensor keeps running: only the lit pixels go.
pub const BLANK_MS: u32 = 30_000;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(u8)]
pub enum State {
    Idle = 0,
    Measuring = 1,
    Unsupported = 2,
    Stopped = 3,
    Closing = 4,
    WakeScreen = 5,
}

#[derive(Clone, Copy)]
struct Span {
    from: u32,
    ms: u32,
}

impl Span {
    fn left(self, now: u32) -> Option<u32> {
        let gone = now.wrapping_sub(self.from);
        (gone < self.ms).then(|| self.ms - gone)
    }
}

pub struct Model {
    epoch: u32,
    seq: u16,
    lease: Option<Span>,
    grace: Option<Span>,
    stopped: bool,
    /// The user's choice to let the screen sleep while a computer reads; a dark screen can pause the app.
    may_sleep: bool,
    unsupported: bool,
    /// The sensor is requested; since when; a HEART event and a reading arrived since then.
    asked: Option<u32>,
    heard: bool,
    read: bool,
    bpm: u8,
    worn: bool,
    /// Black until tapped; else counting from `tapped`.
    blank: bool,
    tapped: u32,
}

impl Model {
    pub const fn new() -> Model {
        Model {
            epoch: 0,
            seq: 0,
            lease: None,
            grace: None,
            stopped: false,
            may_sleep: false,
            unsupported: false,
            asked: None,
            heard: false,
            read: false,
            bpm: 0,
            worn: false,
            blank: false,
            tapped: 0,
        }
    }

    pub fn launch(&mut self, now: u32) {
        self.grace = Some(Span { from: now, ms: GRACE_MS });
        self.tap(now);
    }

    /// A touch of the app: shows the picture for another [`BLANK_MS`].
    pub fn tap(&mut self, now: u32) {
        self.blank = false;
        self.tapped = now;
    }

    pub fn blank(&self) -> bool {
        self.blank
    }

    /// A message from the computer; `false` if it is not HB1.
    pub fn message(&mut self, m: &[u8], now: u32) -> bool {
        if m.len() < 7 || m[0] != MAGIC || m[1] != VERSION {
            return false;
        }
        let epoch = u32::from_le_bytes([m[3], m[4], m[5], m[6]]);
        match m[2] {
            LEASE if m.len() == 8 && (1..=120).contains(&m[7]) => {
                self.epoch = epoch;
                self.lease = Some(Span { from: now, ms: u32::from(m[7]) * 1000 });
                self.grace = None;
            }
            STOP if epoch == self.epoch => {
                self.lease = None;
                self.grace = None;
            }
            _ => return false,
        }
        true
    }

    /// Drops spans that ran out (before the clock can wrap back into them).
    pub fn expire(&mut self, now: u32) {
        self.lease = self.lease.filter(|s| s.left(now).is_some());
        self.grace = self.grace.filter(|s| s.left(now).is_some());
        self.blank |= now.wrapping_sub(self.tapped) >= BLANK_MS;
    }

    /// The user's switch on the watch.
    pub fn toggle(&mut self, now: u32) {
        self.stopped = !self.stopped;
        if !self.stopped && self.lease.is_none() {
            self.launch(now);
        }
    }

    pub fn toggle_screen(&mut self) {
        self.may_sleep = !self.may_sleep;
    }

    pub fn keeps_screen(&self) -> bool {
        !self.may_sleep
    }

    pub fn stopped(&self) -> bool {
        self.stopped
    }

    pub fn leased(&self) -> bool {
        self.lease.is_some()
    }

    pub fn want_sensor(&self) -> bool {
        !self.stopped && !self.unsupported && (self.lease.is_some() || self.grace.is_some())
    }

    pub fn sensor_asked(&self) -> bool {
        self.asked.is_some()
    }

    /// `heart_rate()` was called with `on` and answered `result`.
    pub fn sensor(&mut self, on: bool, result: i32, now: u32) {
        self.unsupported |= on && result != 0;
        self.asked = (on && result == 0).then_some(now);
        self.heard = false;
        self.read = false;
        self.bpm = 0;
        self.worn = false;
    }

    /// A HEART event. One that arrives after the sensor was released (the panel was dark) is ignored.
    pub fn heart(&mut self, bpm: i16, worn: bool) {
        if self.asked.is_none() {
            return;
        }
        self.heard = true;
        self.worn = worn;
        self.bpm = if worn { bpm.clamp(0, 255) as u8 } else { 0 };
        self.read |= self.bpm > 0;
    }

    pub fn bpm(&self) -> u8 {
        self.bpm
    }

    pub fn worn(&self) -> bool {
        self.worn
    }

    /// Held while a computer reads (unless the user lets it sleep), else only until the first reading.
    pub fn hold_screen(&self, now: u32) -> bool {
        self.asked.is_some_and(|from| {
            (!self.may_sleep && self.lease.is_some()) || (!self.read && now.wrapping_sub(from) < HOLD_MS)
        })
    }

    pub fn state(&self, now: u32) -> State {
        if self.stopped {
            State::Stopped
        } else if self.unsupported {
            State::Unsupported
        } else if self.asked.is_some_and(|from| !self.heard && now.wrapping_sub(from) >= WAKE_MS) {
            State::WakeScreen
        } else if self.lease.is_some() {
            State::Measuring
        } else {
            State::Idle
        }
    }

    /// How long the event loop may sleep before something here changes by itself.
    pub fn wait(&self, now: u32) -> u32 {
        let mut wait = u32::MAX;
        for span in [self.lease, self.grace].into_iter().flatten() {
            wait = wait.min(span.left(now).unwrap_or(0));
        }
        if !self.blank {
            wait = wait.min(BLANK_MS.saturating_sub(now.wrapping_sub(self.tapped)));
        }
        if let Some(from) = self.asked {
            let gone = now.wrapping_sub(from);
            if !self.heard && gone < WAKE_MS {
                wait = wait.min(WAKE_MS - gone);
            }
            if !self.read && gone < HOLD_MS {
                wait = wait.min(HOLD_MS - gone);
            }
        }
        wait
    }

    pub fn report(&mut self, state: State, now: u32, battery: u8) -> [u8; REPORT_LEN] {
        let mut r = [0; REPORT_LEN];
        r[..3].copy_from_slice(&[MAGIC, VERSION, REPORT]);
        r[3..7].copy_from_slice(&self.epoch.to_le_bytes());
        r[7..9].copy_from_slice(&self.seq.to_le_bytes());
        r[9..13].copy_from_slice(&now.to_le_bytes());
        r[13] = state as u8;
        r[14] = u8::from(self.worn);
        r[15] = if state == State::Measuring { self.bpm } else { 0 };
        r[16] = battery;
        self.seq = self.seq.wrapping_add(1);
        r
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const LEASE_V: [u8; 8] = [0x48, 1, 1, 0x44, 0x33, 0x22, 0x11, 0x14];
    const STOP_V: [u8; 7] = [0x48, 1, 2, 0x44, 0x33, 0x22, 0x11];

    fn on(m: &mut Model, now: u32) {
        assert!(m.want_sensor());
        m.sensor(true, 0, now);
    }

    #[test]
    fn report_golden() {
        let mut m = Model::new();
        assert!(m.message(&LEASE_V, 0));
        on(&mut m, 0);
        m.heart(82, true);
        m.seq = 7;
        assert_eq!(
            m.report(State::Measuring, 123_456, 90),
            [0x48, 1, 0x81, 0x44, 0x33, 0x22, 0x11, 7, 0, 0x40, 0xE2, 1, 0, 1, 1, 0x52, 0x5A, 0]
        );
    }

    #[test]
    fn lease_runs_out_and_turns_the_sensor_off() {
        let mut m = Model::new();
        assert!(m.message(&LEASE_V, 1000));
        assert_eq!(m.wait(1000), 20_000);
        m.expire(20_999);
        assert!(m.want_sensor());
        m.expire(21_000);
        assert!(!m.want_sensor() && !m.leased());
        assert_eq!(m.state(21_000), State::Idle);
    }

    #[test]
    fn lease_across_the_clock_wrap() {
        let mut m = Model::new();
        assert!(m.message(&LEASE_V, u32::MAX - 100));
        m.expire(5_000);
        assert!(m.leased());
        m.expire(20_000);
        assert!(!m.leased());
    }

    #[test]
    fn launch_grace_then_idle() {
        let mut m = Model::new();
        m.launch(0);
        assert!(m.want_sensor());
        assert_eq!(m.state(0), State::Idle, "no computer yet");
        m.expire(GRACE_MS);
        assert!(!m.want_sensor());
    }

    #[test]
    fn stop_ends_the_lease_only_for_its_epoch() {
        let mut m = Model::new();
        m.message(&LEASE_V, 0);
        assert!(!m.message(&[0x48, 1, 2, 9, 9, 9, 9], 1));
        assert!(m.leased());
        assert!(m.message(&STOP_V, 1));
        assert!(!m.leased());
    }

    #[test]
    fn junk_is_ignored() {
        let mut m = Model::new();
        for junk in [&b""[..], b"hello!!!", &[0x48, 2, 1, 0, 0, 0, 0, 9], &[0x48, 1, 1, 0, 0, 0, 0, 0]] {
            assert!(!m.message(junk, 0));
        }
        assert!(!m.leased());
    }

    #[test]
    fn dark_panel_asks_to_wake() {
        let mut m = Model::new();
        m.message(&LEASE_V, 0);
        on(&mut m, 0);
        assert_eq!(m.state(WAKE_MS - 1), State::Measuring);
        assert_eq!(m.state(WAKE_MS), State::WakeScreen);
        m.heart(0, true);
        assert_eq!(m.state(WAKE_MS), State::Measuring);
    }

    #[test]
    fn screen_held_while_a_computer_reads() {
        let mut m = Model::new();
        m.message(&LEASE_V, 0);
        on(&mut m, 0);
        m.heart(70, true);
        assert!(m.hold_screen(HOLD_MS + 1));
        m.expire(20_000);
        assert!(!m.hold_screen(20_000), "the computer is gone");
    }

    #[test]
    fn screen_allowed_to_sleep_is_held_only_until_the_first_reading() {
        let mut m = Model::new();
        m.toggle_screen();
        m.message(&LEASE_V, 0);
        on(&mut m, 0);
        assert!(m.hold_screen(0));
        assert!(!m.hold_screen(HOLD_MS));
        m.heart(70, true);
        assert!(!m.hold_screen(1));
    }

    #[test]
    fn blank_after_30_s_until_tapped() {
        let mut m = Model::new();
        m.launch(1000);
        m.message(&LEASE_V, 1000);
        on(&mut m, 1000);
        m.heart(70, true);
        m.expire(BLANK_MS + 999);
        assert!(!m.blank());
        m.message(&LEASE_V, BLANK_MS + 999);
        assert_eq!(m.wait(BLANK_MS + 999), 1);
        m.expire(BLANK_MS + 1000);
        assert!(m.blank());
        assert!(m.hold_screen(BLANK_MS + 1000), "black, not off: the app keeps running");
        assert!(m.wait(BLANK_MS + 1000) > 0, "no busy loop once black");
        m.expire(5);
        assert!(m.blank(), "stays black across the clock wrap");
        m.tap(40_000);
        assert!(!m.blank());
        m.expire(40_000 + BLANK_MS);
        assert!(m.blank());
    }

    #[test]
    fn off_wrist_and_released_sensor_give_no_reading() {
        let mut m = Model::new();
        m.message(&LEASE_V, 0);
        on(&mut m, 0);
        m.heart(70, false);
        assert_eq!(m.bpm(), 0);
        m.heart(70, true);
        m.sensor(false, 0, 1);
        m.heart(70, true);
        assert_eq!(m.bpm(), 0);
    }

    #[test]
    fn old_loader_and_user_switch() {
        let mut m = Model::new();
        m.message(&LEASE_V, 0);
        m.sensor(true, -22, 0);
        assert_eq!((m.state(0), m.want_sensor()), (State::Unsupported, false));
        m.toggle(0);
        assert_eq!(m.state(0), State::Stopped);
    }
}
