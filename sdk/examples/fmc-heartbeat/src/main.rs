//! FMC Heartbeat: streams the live heart rate to the computer (heartbeat/README.md). The sensor runs only while the
//! computer holds a lease (and briefly after launch). The screen stays on while the computer reads, unless the
//! user lets it sleep: a dark screen paused the app on real hardware. To save power the picture goes black after
//! 30 s until tapped. Heart-rate
//! values are personal data: shown here and sent to the computer that asked, never logged or stored.
#![cfg_attr(any(target_os = "none", wp2_sim), no_main, cfg_attr(target_os = "none", no_std))]

#[cfg_attr(not(target_os = "none"), allow(dead_code))]
mod model;

#[cfg(not(any(target_os = "none", wp2_sim)))]
fn main() {}

#[cfg(any(target_os = "none", wp2_sim))]
mod device {
    use crate::model::{Model, State};
    use cmf_wp2_app::lv::*;
    use cmf_wp2_app::{stock, Api, BUTTON, HEART, LV, MESSAGE, MSG_MAX};

    cmf_wp2_app::entry!(main);
    cmf_wp2_app::app_icon!();

    const SMALL: u8 = 1;
    const BIG: u8 = 2;
    const CLICKED: i16 = 7;
    const NOT_CONNECTED: i32 = -107;

    static mut MODEL: Model = Model::new();

    struct Screen {
        bpm: Obj,
        note: Obj,
        button: Obj,
        lit: Obj,
        /// A black sheet over everything; a tap removes it.
        cover: Obj,
        covered: bool,
        shown: Option<(u8, &'static str, bool, bool)>,
    }

    fn build(lv: &Lv, b: &mut Batch) -> Result<Screen, LvError> {
        stock::font(b)?;
        b.font(SMALL, StockFont::F24M)?;
        b.font(BIG, StockFont::F48M)?;
        b.submit(lv)?;
        stock::theme(b)?;
        let (root, _) = stock::page(b)?;
        b.flex(root, Flow::Column, FlexAlign::Start, FlexAlign::Center, FlexAlign::Center)?;
        b.style(root, Prop::PadRow, 0, 12)?;
        stock::title(b, root, "Heartbeat")?;
        let bpm = b.create(Class::Label, root)?;
        b.style(bpm, Prop::TextFont, 0, i32::from(BIG))?;
        b.text(bpm, "--")?;
        let note = b.create(Class::Label, root)?;
        b.style(note, Prop::TextFont, 0, i32::from(SMALL))?;
        b.style(note, Prop::TextColor, 0, stock::GREY)?;
        b.text(note, "")?;
        let button = stock::row(b, root, "S", "Sharing", "")?;
        b.events(button, &[Ev::Clicked])?;
        let lit = stock::row(b, root, "L", "Screen", "")?;
        b.events(lit, &[Ev::Clicked])?;
        // created last, so it lies on top
        let cover = b.create(Class::Obj, ROOT)?;
        b.size(cover, 466, 466)?;
        b.align(cover, Align::Center, 0, 0)?;
        for p in [Prop::BorderWidth, Prop::Radius, Prop::BgColor] {
            b.style(cover, p, 0, 0)?;
        }
        b.style(cover, Prop::BgOpa, 0, 255)?;
        b.flags(cover, &[Flag::Hidden, Flag::Clickable], &[Flag::Scrollable])?;
        b.events(cover, &[Ev::Clicked])?;
        b.submit(lv)?;
        Ok(Screen { bpm, note, button, lit, cover, covered: false, shown: None })
    }

    impl Screen {
        fn cover(&mut self, lv: &Lv, b: &mut Batch, on: bool) {
            if self.covered == on {
                return;
            }
            let hidden: &[Flag] = &[Flag::Hidden];
            let (set, clear) = if on { (&[][..], hidden) } else { (hidden, &[][..]) };
            if b.flags(self.cover, set, clear).is_ok() && b.submit(lv).is_ok() {
                self.covered = on;
            }
        }

        /// Sends only what changed: a redraw costs battery.
        fn show(&mut self, lv: &Lv, b: &mut Batch, bpm: u8, note: &'static str, sharing: bool, lit: bool) {
            if self.shown == Some((bpm, note, sharing, lit)) {
                return;
            }
            let mut digits = [b'0' + bpm / 100, b'0' + bpm / 10 % 10, b'0' + bpm % 10];
            let skip = usize::from(bpm < 100) + usize::from(bpm < 10);
            let text = if bpm == 0 { "--" } else { core::str::from_utf8(&digits[skip..]).unwrap_or("--") };
            let ok = b.text(self.bpm, text).is_ok()
                && b.text(self.note, note).is_ok()
                // the row's children follow it: circle, letter, name, detail
                && b.text(Obj(self.button.0 + 4), if sharing { "On" } else { "Off" }).is_ok()
                && b.text(Obj(self.lit.0 + 4), if lit { "Stays on" } else { "Sleeps" }).is_ok()
                && b.submit(lv).is_ok();
            digits.fill(0);
            self.shown = ok.then_some((bpm, note, sharing, lit));
        }
    }

    fn note(state: State, worn: bool, bpm: u8, host: bool) -> &'static str {
        match state {
            State::Stopped => "Sharing is off",
            State::Unsupported => "Update the App Loader",
            State::WakeScreen => "Wake the screen",
            _ if !host => "Pair the watch once",
            State::Idle => "Waiting for computer",
            _ if bpm > 0 => "bpm, sharing",
            _ if !worn => "Wear the watch",
            _ => "Measuring...",
        }
    }

    fn main(api: &'static Api) -> i32 {
        let Some((lv, mut b)) = api.lv().zip(Batch::new()) else { return 1 };
        let Ok(mut screen) = build(&lv, &mut b) else { return 1 };
        // only this function, on the app's one thread, reaches MODEL
        let model = unsafe { &mut *core::ptr::addr_of_mut!(MODEL) };
        model.launch(api.now());
        let mut sent: Option<State> = None;
        // false after send() said no host is bound
        let mut host = true;
        let mut held = false;
        loop {
            let now = api.now();
            model.expire(now);
            let want = model.want_sensor();
            if want != model.sensor_asked() {
                let result = api.heart_rate(want);
                model.sensor(want, result, now);
            }
            let hold = model.hold_screen(now);
            if hold != held {
                api.keep_screen_on(hold);
                held = hold;
            }
            let state = model.state(now);
            // state changes; readings go out with their HEART event below
            if sent != Some(state) && sent.is_some() {
                host = send(api, model, state, now);
            }
            sent = Some(state);
            screen.cover(&lv, &mut b, model.blank());
            // nothing to redraw behind the black sheet
            if !model.blank() {
                screen.show(&lv, &mut b, model.bpm(), note(state, model.worn(), model.bpm(), host), !model.stopped(), model.keeps_screen());
            }

            let Some(e) = api.event(model.wait(now)) else { continue };
            let now = api.now();
            match e.kind {
                HEART => {
                    model.heart(e.delta, e.x != 0);
                    if model.leased() {
                        host = send(api, model, model.state(now), now);
                        sent = Some(model.state(now));
                    }
                }
                MESSAGE => {
                    let mut buf = [0u8; MSG_MAX];
                    while let Some(m) = api.recv(&mut buf) {
                        if model.message(m, now) {
                            host = true;
                            // answer the computer at once
                            sent = Some(State::Closing);
                        }
                    }
                }
                LV if e.x == screen.cover.0 as i16 && e.y == CLICKED => model.tap(now),
                LV if e.x == screen.button.0 as i16 && e.y == CLICKED => {
                    model.tap(now);
                    model.toggle(now);
                }
                LV if e.x == screen.lit.0 as i16 && e.y == CLICKED => {
                    model.tap(now);
                    model.toggle_screen();
                }
                BUTTON => break,
                // PAUSE and RESUME need nothing: the loader stops the sensor while paused and starts it again
                _ => {}
            }
        }
        if model.leased() {
            send(api, model, State::Closing, api.now());
        }
        0
    }

    /// `false` only if the watch has no bound host; a full outbox drops the report (a newer one follows).
    fn send(api: &Api, model: &mut Model, state: State, now: u32) -> bool {
        let battery = api.battery().map_or(255, |b| b.percent);
        api.send(&model.report(state, now, battery)) != NOT_CONNECTED
    }
}
