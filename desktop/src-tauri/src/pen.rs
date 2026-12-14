//! The pen as the system sees it, handed to the page (see pen.js for why).
use gtk::{gdk, glib, prelude::*};
use std::cell::RefCell;
use std::rc::Rc;
use std::time::Duration;

#[derive(Default)]
struct Pen {
    points: Vec<String>,
    near: bool,
    touching: bool,
    side: bool, // the button on its side
    waiting: bool,
}

pub fn give(window: &tauri::WebviewWindow) {
    let page = window.clone();
    let _ = window.with_webview(move |v| {
        let view = v.inner();
        let pen: Rc<RefCell<Pen>> = Rc::default();
        let send = {
            let pen = pen.clone();
            Rc::new(move || {
                let points = std::mem::take(&mut pen.borrow_mut().points);
                if !points.is_empty() {
                    let _ = page.eval(format!("window.__quantaPen?.([{}])", points.join(",")));
                }
            })
        };
        view.connect_event(move |_, e| {
            let kind = e.event_type();
            if !matches!(kind, gdk::EventType::MotionNotify | gdk::EventType::ButtonPress | gdk::EventType::ButtonRelease | gdk::EventType::ProximityOut) {
                return glib::Propagation::Proceed;
            }
            let source = e.source_device().map(|d| d.source());
            let eraser = source == Some(gdk::InputSource::Eraser);
            let is_pen = eraser || source == Some(gdk::InputSource::Pen);
            let mut now = false; // before WebKit gets the event itself
            {
                let mut p = pen.borrow_mut();
                let (x, y) = e.coords().unwrap_or_default();
                let pressure = e.axis(gdk::AxisUse::Pressure).unwrap_or(0.0);
                let buttons = if eraser { 32 } else if p.side { 3 } else { 1 };
                let add = |p: &mut Pen, what: &str| p.points.push(format!("[{what:?},{x:.2},{y:.2},{pressure:.4},{buttons}]"));
                if !is_pen {
                    if p.near && !p.touching {
                        p.near = false;
                        add(&mut p, "mouse");
                        now = true;
                    }
                } else {
                    if !p.near {
                        p.near = true;
                        if let Some(w) = e.window() {
                            w.set_event_compression(false); // otherwise only one point per screen frame
                        }
                        add(&mut p, "near");
                        now = true;
                    }
                    match kind {
                        gdk::EventType::ButtonPress if e.button() == Some(1) => {
                            p.touching = true;
                            add(&mut p, "down");
                            now = true;
                        }
                        gdk::EventType::ButtonPress => p.side = true,
                        gdk::EventType::ButtonRelease if e.button() != Some(1) => p.side = false,
                        gdk::EventType::MotionNotify if p.touching => add(&mut p, "move"),
                        gdk::EventType::ButtonRelease | gdk::EventType::ProximityOut if p.touching => {
                            p.touching = false;
                            add(&mut p, "up");
                            now = true;
                        }
                        _ => {}
                    }
                }
            }
            if now {
                send();
            } else if !pen.borrow().points.is_empty() && !pen.borrow().waiting {
                pen.borrow_mut().waiting = true;
                let (pen, send) = (pen.clone(), send.clone());
                glib::timeout_add_local_once(Duration::from_millis(4), move || {
                    pen.borrow_mut().waiting = false;
                    send();
                });
            }
            glib::Propagation::Proceed
        });
    });
}
