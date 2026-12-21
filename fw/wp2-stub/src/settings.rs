//! "Double press" in the stock Settings list (stub 21, header version 13): a 14th row after the stock 13, built as
//! they are, with the picked app (layout::DOUBLE_PATH) as its subtitle, as Haptic shows its level. A tap opens the
//! loader's picker (StubRam.launch = LAUNCH_PICK), which writes the file and pops back here; the list is laid out
//! again then, so the subtitle is fresh. `wp2apps firmware` points setlist_view's descriptor (0x101F1EB8, its layout
//! at +0xC) at `wp2_settings_layout` (docs/recon.md "Settings: Double press").

use core::mem::{offset_of, transmute};
use wp2_core::fs;
use wp2_core::layout::{stub_ram, StubRam, DOUBLE_PATH, LAUNCH_PICK, STUB_RAM};

const STOCK_LAYOUT: usize = 0x100B_5329;
const VIMG_CREATE: usize = 0x1005_A015;
const VIMG_SET_SRC: usize = 0x1005_A02D;
const OBJ_ADD_FLAG: usize = 0x1012_8D39;
const OBJ_ADD_EVENT_CB: usize = 0x1012_5A95;
const OBJ_ALIGN_TO: usize = 0x1012_A87D;
// (row, icon, title, subtitle, view data): the stock row's icon, title and subtitle labels (0x101B429E)
const ROW_FILL: usize = 0x101B_429F;
const OPEN_VIEW: usize = 0x1018_98BD;
const LOADER_VIEW: u32 = 0xF0;

// view data (`*(view + 0x14)`): the list +4, the 13 rows from +8, their icons from +0x84 (lv_img_dsc, 12 bytes
// each), the rows' background image +0x12C, their titles from +0x144 (8 bytes each); ours shows row 0's icon, the
// watch of "Watch face settings"
const CONT: usize = 4;
const ROWS: usize = 8;
const COUNT: usize = 13;
const ROW_BG: usize = 0x12C;
const ICON: usize = 0x84;
const CLICKABLE: u32 = 2;
const CLICKED: u32 = 7;
const OUT_BOTTOM_LEFT: u32 = 0xD;
const GAP: i32 = 8;

#[repr(C)]
struct TextRec {
    text: *const u8,
    zero: u32,
}

unsafe impl Sync for TextRec {}

static TITLE: TextRec = TextRec { text: b"Double press\0".as_ptr(), zero: 0 };
static SUBTITLE: TextRec =
    TextRec { text: (STUB_RAM as usize + offset_of!(StubRam, pick_name)) as *const u8, zero: 0 };

macro_rules! stock {
    ($addr:expr, fn($($t:ty),*) -> $r:ty) => {
        unsafe { transmute::<usize, extern "C" fn($($t),*) -> $r>($addr) }
    };
}

pub extern "C" fn wp2_settings_layout(view: *mut u8) -> i32 {
    let rc = stock!(STOCK_LAYOUT, fn(*mut u8) -> i32)(view);
    if rc == 0 {
        add_row(unsafe { *(view.add(0x14) as *const *mut u8) });
    }
    rc
}

fn add_row(data: *mut u8) {
    if data.is_null() {
        return;
    }
    let word = |off: usize| unsafe { *(data.add(off) as *const *mut u8) };
    let (cont, last) = (word(CONT), word(ROWS + 4 * (COUNT - 1)));
    if cont.is_null() || last.is_null() {
        return;
    }
    let row = stock!(VIMG_CREATE, fn(*mut u8) -> *mut u8)(cont);
    if row.is_null() {
        return;
    }
    stock!(OBJ_ADD_FLAG, fn(*mut u8, u32) -> ())(row, CLICKABLE);
    stock!(OBJ_ADD_EVENT_CB, fn(*mut u8, extern "C" fn(*mut u8), u32, *mut u8) -> *mut u8)(row, clicked, CLICKED,
                                                                                         core::ptr::null_mut());
    stock!(VIMG_SET_SRC, fn(*mut u8, *mut u8) -> ())(row, unsafe { data.add(ROW_BG) });
    stock!(OBJ_ALIGN_TO, fn(*mut u8, *mut u8, u32, i32, i32) -> ())(row, last, OUT_BOTTOM_LEFT, 0, GAP);
    read_name();
    stock!(ROW_FILL, fn(*mut u8, *const u8, *const TextRec, *const TextRec, *mut u8) -> ())(
        row, unsafe { data.add(ICON) }, &TITLE, &SUBTITLE, data);
}

/// StubRam.pick_name: the picked app's name from DOUBLE_PATH (after its slot byte), "Off" without one.
fn read_name() {
    let name = &mut stub_ram().pick_name;
    *name = [0; 25];
    let mut f: fs::File = [0; 0x2C];
    let mut n = 0;
    if fs::open(&mut f, DOUBLE_PATH, fs::READ) >= 0 {
        let mut buf = [0u8; 25];
        n = fs::read(&mut f, &mut buf).max(0) as usize;
        fs::close(&mut f);
        if n > 1 {
            name[..n - 1].copy_from_slice(&buf[1..n]);
            name[24] = 0;
        }
    }
    if n <= 1 || name[0] == 0 {
        name[..4].copy_from_slice(b"Off\0");
    }
}

extern "C" fn clicked(_e: *mut u8) {
    stub_ram().launch = LAUNCH_PICK;
    stock!(OPEN_VIEW, fn(u32, u32) -> i32)(LOADER_VIEW, 0);
}
