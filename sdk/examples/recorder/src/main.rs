//! Recorder: records from the watch's mic and plays it back on its speaker. Up to 8 clips of a minute each, kept on
//! the watch. Nothing leaves it: the app sends no messages.
//!
//! A recording is held in memory and written to storage after Stop, so that a slow write never loses sound. Needs an
//! App Loader with the mic, audio, app files and the memory service.
#![cfg_attr(any(target_os = "none", wp2_sim), no_main, cfg_attr(target_os = "none", no_std))]

#[cfg_attr(not(target_os = "none"), allow(dead_code))]
mod model;

#[cfg(not(any(target_os = "none", wp2_sim)))]
fn main() {}

#[cfg(any(target_os = "none", wp2_sim))]
mod device {
    use crate::model::{self, Clip, Decoder, Encoder, Index, Text, CLIPS, MAX_LEN, RATE, VOLUME_MAX};
    use cmf_wp2_app::lv::*;
    use cmf_wp2_app::memory::Memory;
    use cmf_wp2_app::mic::Voice;
    use cmf_wp2_app::{stock, Api, BUTTON, CROWN, FILE_CHUNK, LV, PAUSE, RESUME};
    use core::ptr::addr_of_mut;

    cmf_wp2_app::entry!(main);
    cmf_wp2_app::app_icon!();

    const BIG: u8 = 1;
    const RED: i32 = 0xE187;
    const E_LOADER: i32 = -22;
    /// Sound handed to the speaker in one go. Static: the loader copies only from the app's own block.
    static mut PCM: [u8; 1024] = [0; 1024];
    static mut INDEX: Index = Index::new();

    /// Where to go next.
    enum Go {
        List,
        Record,
        Play(usize),
        Exit,
    }

    struct Ui {
        lv: Lv,
        b: Batch,
        page: Option<Obj>,
    }

    impl Ui {
        fn clear(&mut self) -> Result<(), LvError> {
            if let Some(p) = self.page.take() {
                self.b.del(p)?;
            }
            stock::theme(&mut self.b)
        }

        /// A full screen that does not scroll, so that the crown reaches the app.
        fn screen(&mut self) -> Result<Obj, LvError> {
            self.clear()?;
            let page = self.b.create(Class::Obj, ROOT)?;
            self.b.size(page, 466, 466)?;
            for p in [Prop::PadTop, Prop::PadBottom, Prop::PadLeft, Prop::PadRight, Prop::BorderWidth, Prop::Radius,
                      Prop::BgOpa] {
                self.b.style(page, p, 0, 0)?;
            }
            self.b.flags(page, &[], &[Flag::Scrollable])?;
            self.b.knob(page)?;
            self.page = Some(page);
            Ok(page)
        }

        fn label(&mut self, parent: Obj, text: &str, y: i16, colour: i32) -> Result<Obj, LvError> {
            let l = self.b.create(Class::Label, parent)?;
            self.b.text(l, text)?;
            self.b.style(l, Prop::TextColor, 0, colour)?;
            self.b.align(l, Align::Center, 0, y)?;
            Ok(l)
        }

        fn big(&mut self, parent: Obj, text: &str, y: i16) -> Result<Obj, LvError> {
            let l = self.label(parent, text, y, stock::WHITE)?;
            self.b.style(l, Prop::TextFont, 0, i32::from(BIG))?;
            Ok(l)
        }

        fn bar(&mut self, parent: Obj, y: i16) -> Result<Obj, LvError> {
            let bar = self.b.create(Class::Bar, parent)?;
            self.b.size(bar, 300, 12)?;
            self.b.align(bar, Align::Center, 0, y)?;
            self.b.range(bar, 0, 100)?;
            self.b.style(bar, Prop::BgColor, 0, stock::ROW_BG)?;
            self.b.style(bar, Prop::BgColor, stock::INDICATOR, stock::ACCENT)?;
            Ok(bar)
        }

        /// A round-ended button; returns (it, its label).
        fn button(&mut self, parent: Obj, text: &str, x: i16, y: i16, colour: i32) -> Result<(Obj, Obj), LvError> {
            let button = self.b.create(Class::Btn, parent)?;
            self.b.size(button, 150, 88)?;
            self.b.align(button, Align::Center, x, y)?;
            self.b.style(button, Prop::Radius, 0, stock::CIRCLE)?;
            self.b.style(button, Prop::BgColor, 0, colour)?;
            self.b.events(button, &[Ev::Clicked])?;
            let label = self.label(button, text, 0, stock::WHITE)?;
            Ok((button, label))
        }

        fn submit(&mut self) -> Result<(), LvError> {
            self.b.submit(&self.lv)
        }

        /// A message until back is pressed.
        fn message(&mut self, api: &Api, first: &str, second: &str) -> Result<(), LvError> {
            let page = self.screen()?;
            self.label(page, first, -24, stock::WHITE)?;
            self.label(page, second, 24, stock::GREY)?;
            self.b.events(page, &[Ev::Clicked])?;
            self.submit()?;
            loop {
                if api.event(u32::MAX).is_some_and(|e| e.kind == BUTTON || (e.kind == LV && e.x as u16 == page.0)) {
                    return Ok(());
                }
            }
        }
    }

    fn clicked(e: &cmf_wp2_app::Event, o: Obj) -> bool {
        e.kind == LV && e.x as u16 == o.0
    }

    fn save_index(api: &Api, index: &Index) {
        api.save(&index.to_bytes());
    }

    fn list(api: &Api, ui: &mut Ui, index: &Index) -> Result<Go, LvError> {
        ui.clear()?;
        let (page, _) = stock::page(&mut ui.b)?;
        ui.page = Some(page);
        stock::title(&mut ui.b, page, "Recorder")?;
        let full = index.free().is_none();
        let record = stock::row(&mut ui.b, page, "R", if full { "Full" } else { "Record" }, "")?;
        ui.b.style(Obj(record.0 + 1), Prop::BgColor, 0, RED)?; // the row's circle
        ui.submit()?; // the rows do not fit in one batch
        let (order, n) = index.newest_first();
        let mut rows = [ROOT; CLIPS];
        for (i, &slot) in order[..n].iter().enumerate() {
            let clip = &index.clips[slot];
            let length = Text::new().time(clip.len as usize);
            rows[i] = stock::row(&mut ui.b, page, "", model::title(clip).get(), "")?;
            // the length goes in the circle, where a letter would be (the label after the row and its circle)
            ui.b.text(Obj(rows[i].0 + 2), length.get())?;
            ui.submit()?;
        }
        loop {
            let Some(e) = api.event(u32::MAX) else { continue };
            if e.kind == BUTTON {
                return Ok(Go::Exit);
            }
            if clicked(&e, record) {
                if !full {
                    return Ok(Go::Record);
                }
                ui.message(api, "8 clips saved", "Delete one first")?;
                return Ok(Go::List);
            }
            if let Some(i) = rows[..n].iter().position(|&r| clicked(&e, r)) {
                return Ok(Go::Play(order[i]));
            }
        }
    }

    fn record(api: &'static Api, ui: &mut Ui, index: &mut Index, sound: &mut [u8]) -> Result<Go, LvError> {
        let Some(slot) = index.free() else { return Ok(Go::List) };
        let page = ui.screen()?;
        let status = ui.label(page, "Wait...", -104, stock::GREY)?;
        let time = ui.big(page, "0:00", -40)?;
        let level = ui.bar(page, 26)?;
        let (stop, _) = ui.button(page, "Stop", 0, 110, RED)?;
        ui.submit()?;
        let time_now = api.time();
        let (mut voice, opened) = Voice::start(api);
        if opened < 0 {
            ui.message(api, "No microphone", if opened == E_LOADER { "Update the App Loader" } else { "Try again" })?;
            return Ok(Go::List);
        }
        let mut encoder = Encoder::new();
        let (mut drawn, mut ready, mut failed) = (api.now(), false, 0);
        loop {
            let measured = voice.channels != 0;
            let got = voice.pump(api, |s| encoder.push(s, sound));
            if got < 0 {
                failed = got;
                break;
            }
            if measured && !ready {
                ready = true;
                ui.b.text(status, "Recording")?;
                ui.b.style(status, Prop::TextColor, 0, RED)?;
                ui.submit()?;
            }
            if api.now().wrapping_sub(drawn) >= 200 {
                drawn = api.now();
                ui.b.text(time, Text::new().time(encoder.len).get())?;
                // speech on the real watch peaks near 3500
                ui.b.value(level, (voice.take_level() / 40).min(100), false)?;
                ui.submit()?;
            }
            if encoder.len >= sound.len() {
                break;
            }
            // a popup stops the mic: what is there is kept
            match api.event(10) {
                Some(e) if e.kind == BUTTON || clicked(&e, stop) => break,
                Some(e) if e.kind == PAUSE => {
                    while !api.event(u32::MAX).is_some_and(|e| e.kind == RESUME) {}
                    break;
                }
                _ => {}
            }
        }
        Voice::stop(api);
        if encoder.len < RATE / 2 {
            let why = if failed < 0 { "Microphone failed" } else { "Too short" };
            ui.message(api, why, "Nothing was saved")?;
            return Ok(Go::List);
        }
        let len = encoder.len;
        if !write(api, ui, slot, &sound[..len])? {
            ui.message(api, "Could not save", "Storage full?")?;
            return Ok(Go::List);
        }
        let mut clip = Clip { len: len as u32, seq: index.next_seq(), ..Clip::default() };
        if let Some(t) = time_now {
            (clip.month, clip.day, clip.hour, clip.minute) = (t.month, t.day, t.hour, t.minute);
        }
        index.clips[slot] = clip;
        save_index(api, index);
        Ok(Go::Play(slot))
    }

    /// Writes the clip to its file, showing how far it is.
    fn write(api: &Api, ui: &mut Ui, slot: usize, sound: &[u8]) -> Result<bool, LvError> {
        let page = ui.screen()?;
        ui.label(page, "Saving...", -24, stock::WHITE)?;
        let done = ui.bar(page, 30)?;
        ui.submit()?;
        api.keep_screen_on(true); // writes run on the screen's own tick
        let name = model::file_name(slot);
        let mut ok = true;
        for (i, part) in sound.chunks(FILE_CHUNK).enumerate() {
            if api.file_write(name, part, i > 0) != part.len() as i32 {
                api.file_delete(name);
                ok = false;
                break;
            }
            if i % 8 == 7 {
                ui.b.value(done, (i * FILE_CHUNK * 100 / sound.len()) as i32, false)?;
                ui.submit()?;
            }
            // an unread BUTTON would get the app stopped after a second
            while api.event(0).is_some() {}
        }
        api.keep_screen_on(false);
        Ok(ok)
    }

    fn play(api: &Api, ui: &mut Ui, index: &mut Index, slot: usize, sound: &mut [u8]) -> Result<Go, LvError> {
        let clip = index.clips[slot];
        let len = (clip.len as usize).min(sound.len());
        let sound = &mut sound[..len];
        if api.file_read(model::file_name(slot), 0, sound) != len as i32 {
            ui.message(api, "Could not read", "The clip is removed")?;
            api.file_delete(model::file_name(slot));
            index.clips[slot] = Clip::default();
            save_index(api, index);
            return Ok(Go::List);
        }
        let volume = |v: u8| Text::new().str("Volume ").num(v.into(), 1);
        let page = ui.screen()?;
        ui.label(page, model::title(&clip).get(), -150, stock::ACCENT)?;
        let time = ui.big(page, "0:00", -84)?;
        ui.label(page, Text::new().str("of ").time(len).get(), -36, stock::GREY)?;
        let progress = ui.bar(page, 4)?;
        let (toggle, toggle_label) = ui.button(page, "Play", -82, 68, stock::ROW_BG)?;
        let (delete, delete_label) = ui.button(page, "Delete", 82, 68, stock::ROW_BG)?;
        let loud = ui.label(page, volume(index.volume).get(), 152, stock::GREY)?;
        ui.submit()?;

        // `pending` is what the speaker has not taken yet of the last piece
        let (mut decoder, mut playing, mut pending, mut sure) = (Decoder::new(), false, (0, 0), false);
        let (mut drawn, mut end_at): (u32, Option<u32>) = (api.now(), None);
        let stored_volume = index.volume;
        let next = loop {
            let mut finished = false;
            if playing {
                // one app thread
                let pcm = unsafe { &mut *addr_of_mut!(PCM) };
                loop {
                    if pending.0 == pending.1 {
                        pending = (0, decoder.next(sound, index.volume, pcm));
                        if pending.1 == 0 {
                            break;
                        }
                    }
                    let took = api.audio_write(&pcm[pending.0..pending.1]);
                    if took <= 0 {
                        break;
                    }
                    pending.0 += took as usize;
                }
                if decoder.at >= len && pending.0 == pending.1 && api.audio_queued() == 0 {
                    // the track itself still holds a little
                    let at = *end_at.get_or_insert(api.now().wrapping_add(300));
                    finished = api.now().wrapping_sub(at) as i32 >= 0;
                }
            }
            if finished || (playing && api.now().wrapping_sub(drawn) >= 250) {
                drawn = api.now();
                // what was handed over, less what still waits to be heard
                let waiting = api.audio_queued().max(0) as usize / 16 + (pending.1 - pending.0) / 16;
                let heard = if finished { len } else { decoder.at.saturating_sub(waiting) };
                ui.b.text(time, Text::new().time(heard).get())?;
                ui.b.value(progress, (heard * 100 / len.max(1)) as i32, false)?;
                if finished {
                    api.audio_close();
                    playing = false;
                    (decoder, pending, end_at) = (Decoder::new(), (0, 0), None);
                    ui.b.text(toggle_label, "Play")?;
                }
                ui.submit()?;
            }
            let Some(e) = api.event(if playing { 20 } else { u32::MAX }) else { continue };
            if e.kind == BUTTON {
                break Go::List;
            } else if e.kind == CROWN {
                index.volume = index.volume.saturating_add_signed(e.delta.signum() as i8).min(VOLUME_MAX);
                ui.b.text(loud, volume(index.volume).get())?;
                ui.submit()?;
            } else if e.kind == PAUSE && playing {
                // the loader drops the speaker for the popup; stay paused afterwards
                api.audio_close();
                playing = false;
                ui.b.text(toggle_label, "Play")?;
                ui.submit()?;
            } else if clicked(&e, toggle) {
                if playing {
                    api.audio_close();
                    playing = false;
                } else {
                    let opened = api.audio_open(8);
                    if opened < 0 {
                        ui.message(api, "No speaker", "Update the App Loader")?;
                        break Go::List;
                    }
                    api.audio_volume(100);
                    playing = true;
                }
                ui.b.text(toggle_label, if playing { "Pause" } else { "Play" })?;
                ui.submit()?;
            } else if clicked(&e, delete) {
                if sure {
                    api.file_delete(model::file_name(slot));
                    index.clips[slot] = Clip::default();
                    save_index(api, index);
                    break Go::List;
                }
                sure = true;
                ui.b.text(delete_label, "Sure?")?;
                ui.b.style(delete, Prop::BgColor, 0, RED)?;
                ui.submit()?;
            }
        };
        api.audio_close();
        if index.volume != stored_volume {
            save_index(api, index);
        }
        Ok(next)
    }

    fn run(api: &'static Api, ui: &mut Ui, sound: &mut [u8]) -> Result<(), LvError> {
        // only this function's thread reaches INDEX
        let index = unsafe { &mut *addr_of_mut!(INDEX) };
        let mut stored = [0u8; model::INDEX_LEN];
        let n = api.load(&mut stored);
        *index = Index::from_bytes(&stored[..n.max(0) as usize]);
        let mut go = Go::List;
        loop {
            go = match go {
                Go::List => list(api, ui, index)?,
                Go::Record => record(api, ui, index, sound)?,
                Go::Play(slot) => play(api, ui, index, slot, sound)?,
                Go::Exit => return Ok(()),
            };
        }
    }

    fn main(api: &'static Api) -> i32 {
        let Some((lv, mut b)) = api.lv().zip(Batch::new()) else { return 1 };
        let fonts = stock::font(&mut b).and_then(|_| b.font(BIG, StockFont::F48M)).and_then(|_| b.submit(&lv));
        if fonts.is_err() {
            return 1;
        }
        api.own_back(true); // back stops a recording, or leaves a clip for the list
        let mut ui = Ui { lv, b, page: None };
        let memory = Memory::open(api);
        let Ok(mut arena) = memory.as_ref().map_err(|&e| e).and_then(|m| m.take(16 * 1024..=MAX_LEN)) else {
            let _ = ui.message(api, "Cannot record", if memory.is_ok() { "Not enough memory" } else { "Update the App Loader" });
            return 0;
        };
        match run(api, &mut ui, arena.as_mut_slice()) {
            Ok(()) => 0,
            Err(_) => 2,
        }
    }
}
