//! What draws the pages on Linux, WebKitGTK, is a program apart, and it can die: the window stays there, black. Without the GStreamer "good" plugins it
//! does so at the first sound or video of any page ("autoaudiosink not found").
use std::cell::Cell;
use std::path::Path;
use std::time::{Duration, Instant};

use gtk::prelude::WidgetExt;
use webkit2gtk::{gio, SettingsExt, SnapshotOptions, SnapshotRegion, WebViewExt};

/// Nothing is turned off when there is doubt: only when the folder of plugins is there and that one isn't.
fn no_sound() -> bool {
    let folders = ["/usr/lib/gstreamer-1.0", "/usr/lib64/gstreamer-1.0", "/usr/lib/x86_64-linux-gnu/gstreamer-1.0"].map(Path::new);
    let mut found = folders.iter().filter(|f| f.is_dir()).peekable();
    found.peek().is_some() && !found.any(|f| f.join("libgstautodetect.so").exists())
}

/// `media`: whether this window needs sound and video at all. `gave_up` is called when it died twice in a row.
pub fn care(window: &tauri::WebviewWindow, media: bool, gave_up: impl Fn() + Send + 'static) {
    let _ = window.with_webview(move |v| {
        let view = v.inner();
        if !media || no_sound() {
            if let Some(s) = WebViewExt::settings(&view) {
                s.set_enable_media(false);
                s.set_enable_webaudio(false);
                s.set_enable_media_stream(false);
                s.set_enable_mediasource(false);
            }
        }
        let last = Cell::new(None::<Instant>);
        view.connect_web_process_terminated(move |view, why| {
            eprintln!("o motor das páginas parou: {why:?}");
            if last.replace(Some(Instant::now())).is_some_and(|t| t.elapsed() < Duration::from_secs(30)) {
                gave_up();
            } else {
                view.reload();
            }
        });
    });
}

const WIDE: i32 = 1280;
/// How much of a long page is kept, in widths: the product, the price and the start of the description, two sheets of the PDF.
const TALL: f64 = 2.3;

/// A store in a narrow window shows its page for phones, where the price is far below. This lays the page out wide without touching the window, which a
/// tiling desktop wouldn't let grow anyway. It comes back by itself after the picture.
pub fn widen(window: &tauri::WebviewWindow) {
    let _ = window.with_webview(|v| {
        let view = v.inner();
        let now = view.allocation();
        if now.width() < WIDE {
            view.size_allocate(&gtk::Allocation::new(now.x(), now.y(), WIDE, now.height().max(900)));
        }
    });
}

/// A picture of the page from its top, as a PNG in base64: the proof that goes in the PDF. Longer pages are cut.
pub fn picture(window: &tauri::WebviewWindow, done: impl FnOnce(Option<String>) + Send + 'static) {
    let _ = window.with_webview(move |v| {
        let view = v.inner();
        let again = view.clone();
        let done = {
            let view = view.clone();
            move |p| {
                view.queue_resize();
                done(p);
            }
        };
        view.snapshot(SnapshotRegion::FullDocument, SnapshotOptions::NONE, gio::Cancellable::NONE, move |r| match r.ok().and_then(png) {
            Some(p) => done(Some(p)),
            // a page too long for a picture: only what is on the screen
            None => again.snapshot(SnapshotRegion::Visible, SnapshotOptions::NONE, gio::Cancellable::NONE, move |r| done(r.ok().and_then(png))),
        });
    });
}

fn png(page: cairo::Surface) -> Option<String> {
    use base64::Engine;
    let page = cairo::ImageSurface::try_from(page).ok()?;
    let (scale, _) = page.device_scale();
    let (w, h) = (page.width(), page.height().min((f64::from(page.width()) * TALL) as i32));
    if w < 1 || h < 1 {
        return None;
    }
    let cut = cairo::ImageSurface::create(cairo::Format::Rgb24, w, h).ok()?;
    cut.set_device_scale(scale, scale);
    let c = cairo::Context::new(&cut).ok()?;
    c.set_source_rgb(1.0, 1.0, 1.0);
    c.paint().ok()?;
    c.set_source_surface(&page, 0.0, 0.0).ok()?;
    c.paint().ok()?;
    drop(c);
    let mut out = Vec::new();
    cut.write_to_png(&mut out).ok()?;
    Some(base64::engine::general_purpose::STANDARD.encode(out))
}
