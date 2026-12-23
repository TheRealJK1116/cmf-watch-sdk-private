//! face-dial: a watch face with the time, hands, heart rate, battery, steps and the day's calories against their
//! goal. It draws only while the screen is on: direct display reports `PAUSE` when the panel sleeps. The heart rate
//! is the watch's last reading; the face never starts the sensor. It runs on the official loader: calories, the goal
//! and the heart rate are read from the stock's own RAM (heartbeat/docs/face.md). Values are personal data: shown,
//! never logged or stored.
#![cfg_attr(any(target_os = "none", wp2_sim), no_main, cfg_attr(target_os = "none", no_std))]

#[cfg(test)]
extern crate std;

#[cfg_attr(not(any(test, target_os = "none", wp2_sim)), allow(dead_code))]
mod face;
#[cfg_attr(not(any(test, target_os = "none", wp2_sim)), allow(dead_code))]
mod glyphs;

#[cfg(not(any(target_os = "none", wp2_sim)))]
fn main() {}

#[cfg(any(target_os = "none", wp2_sim))]
mod device {
    use crate::face::{draw, Data};
    use cmf_wp2_app::{Api, AOD, BUTTON, PAUSE, RESUME};
    use cmf_wp2_ui::Fb;

    cmf_wp2_app::entry!(main);
    cmf_wp2_app::app_features!(cmf_wp2_app::FACE);
    cmf_wp2_app::app_icon!();

    // Stock RAM of the Watch Pro 2 firmware the loader runs on (docs/recon.md, "Today's totals", "Goals", "Reading").
    // Read only; apps run privileged, and no MPU region covers it.
    #[cfg(target_os = "none")]
    const KCAL: *const u32 = (0x3800_ACDC + 0x1A4) as *const u32;
    #[cfg(target_os = "none")]
    const KCAL_GOAL: *const u32 = (0x3800_7904 + 8) as *const u32;
    #[cfg(target_os = "none")]
    const LAST_BPM: *const u8 = 0x3804_B310 as *const u8;

    /// The slower values, asked once a minute and on waking.
    fn stats(api: &Api, d: &mut Data) {
        d.battery = api.battery().map(|b| b.percent);
        // `steps` answers on a Watch Pro 2 only (so the addresses above hold), and the stock getter behind it
        // brings the day's totals up to date
        let steps = api.steps().map(|s| s.today);
        d.steps = steps;
        // SAFETY: fixed, aligned addresses in the watch's RAM (the emulator-based simulator has none: not built there)
        #[cfg(target_os = "none")]
        {
            let today = steps.map(|_| unsafe { (KCAL.read_volatile(), KCAL_GOAL.read_volatile()) });
            d.kcal = today.filter(|&(_, goal)| goal > 0);
            d.heart = steps.map(|_| unsafe { LAST_BPM.read_volatile() }).filter(|&bpm| bpm > 0);
        }
    }

    fn main(api: &'static Api) -> i32 {
        api.status_bar(false);
        // without direct display there is no word of the panel sleeping: then once a minute and no second hand
        let mut display = api.display().ok();
        let mut d = Data::default();
        let (mut paused, mut stale) = (false, true);
        let mut minute = u8::MAX;
        loop {
            let t = api.time();
            if let Some(t) = t {
                (d.hour, d.minute, d.weekday) = (t.hour, t.minute, t.weekday);
                d.second = (display.is_some() && !d.ambient).then_some(t.second);
            }
            if !paused {
                // not in the always-on frame: `steps` would wait there for the wake
                if !d.ambient && (stale || minute != d.minute) {
                    stats(api, &mut d);
                    (stale, minute) = (false, d.minute);
                }
                match display.as_mut() {
                    Some(screen) => match screen.acquire() {
                        Ok(mut frame) => {
                            draw(&mut Fb::new(frame.pixels()), &d);
                            paused = frame.present().is_err();
                        }
                        Err(_) => paused = true,
                    },
                    None => {
                        let mut screen = api;
                        draw(&mut screen, &d);
                        api.show();
                    }
                }
            }
            // to the next second or minute; paused, look again now and then in case RESUME got lost
            let wait = match t {
                _ if paused => 10_000,
                Some(t) if d.second.is_some() => 1000 - u32::from(t.millis).min(999),
                Some(t) => (60 - u32::from(t.second)) * 1000 - u32::from(t.millis).min(999),
                None => 1000,
            };
            let Some(e) = api.event(wait) else {
                paused = false;
                continue;
            };
            match e.kind {
                BUTTON => return 0,
                PAUSE => paused = true,
                RESUME => (paused, stale) = (false, true),
                AOD => (d.ambient, paused, stale) = (e.delta != 0, false, true),
                _ => {}
            }
        }
    }
}
