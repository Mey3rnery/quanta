//! The store window: an ordinary site with a small bar on top of it (store.js). The site can't call anything of the app: it has no
//! commands, its cookies live apart from Quanta's, and the bar only speaks through addresses with a word made up each time.
//! The page is read from here, only when the person clicks, and handed to Quanta's page, which saves it with the person's own login.
use std::sync::Mutex;

use serde::Deserialize;
use serde_json::{json, Value};
use tauri::{AppHandle, Manager, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder};

const LABEL: &str = "loja";

#[derive(Default)]
pub struct Store(Mutex<Open>);

#[derive(Default, Clone)]
struct Open {
    word: String,
    /// what Quanta's page wants back with each product (which budget, which item)
    target: Value,
    /// the words of the bar, in the language of Quanta's page
    texts: Value,
}

#[derive(Deserialize)]
struct Ask {
    url: Url,
    target: Value,
    texts: Value,
}

fn detail(url: &Url) -> Option<String> {
    url.query_pairs().find(|(k, _)| k == "d").map(|(_, v)| v.into_owned())
}

/// Only the internet: nothing of the app's own nor of this computer.
fn outside(url: &Url) -> bool {
    let host = url.host_str().unwrap_or_default();
    match url.scheme() {
        "about" | "blob" | "data" => true,
        "http" | "https" => !(host == "localhost" || host.ends_with(".localhost") || host.starts_with("127.") || host == "[::1]") || std::env::var("QUANTA_STORE_LOCAL").is_ok(),
        _ => false,
    }
}

/// `quanta-app:loja?d={url, target, texts}`, from Quanta's page.
pub fn open(app: &AppHandle, url: &Url) -> Option<()> {
    let ask: Ask = serde_json::from_str(&detail(url)?).ok()?;
    if !matches!(ask.url.scheme(), "http" | "https") || !outside(&ask.url) {
        return None;
    }
    let state = app.state::<Store>();
    let word = {
        let mut s = state.0.lock().unwrap();
        if s.word.is_empty() {
            s.word = quanta_link::random_text();
        }
        (s.target, s.texts) = (ask.target, ask.texts);
        s.word.clone()
    };
    if let Some(w) = app.get_webview_window(LABEL) {
        let _ = w.navigate(ask.url);
        let _ = w.unminimize();
        let _ = w.set_focus();
        return Some(());
    }
    let app = app.clone();
    // not from inside the answer to a navigation: on Windows a window made there never opens
    tauri::async_runtime::spawn(async move {
        let folder = app.path().app_data_dir().unwrap_or_default().join("lojas"); // the logins of the stores stay here
        let _ = std::fs::create_dir_all(&folder);
        #[cfg(unix)]
        let _ = std::fs::set_permissions(&folder, std::os::unix::fs::PermissionsExt::from_mode(0o700));
        let (a, b, c) = (app.clone(), app.clone(), word.clone());
        let built = WebviewWindowBuilder::new(&app, LABEL, WebviewUrl::External(ask.url))
            .title("Loja · Quanta")
            .inner_size(1180.0, 800.0)
            .data_directory(folder)
            .initialization_script(include_str!("store.js").replace("__WORD__", &word))
            .on_navigation(move |url| {
                if url.scheme() == "quanta-loja" {
                    if let Some(what) = url.path().strip_prefix(c.as_str()) {
                        asked(&a, what, detail(url));
                    }
                    return false;
                }
                outside(url)
            })
            .on_new_window(move |url, _| {
                if let (Some(w), true) = (b.get_webview_window(LABEL), outside(&url)) {
                    let _ = w.navigate(url);
                }
                tauri::webview::NewWindowResponse::Deny
            })
            .on_download(|_, _| false)
            .on_page_load(|window, _| {
                // the bar is told its words, and not the other way around: a few times, for nobody knows when the page is ready
                tauri::async_runtime::spawn(async move {
                    for wait in [0, 300, 700, 2000, 4000] {
                        tokio::time::sleep(std::time::Duration::from_millis(wait)).await;
                        let texts = window.state::<Store>().0.lock().unwrap().texts.clone();
                        tell(&window, &json!({"texts": texts}));
                    }
                });
            })
            .build();
        match built {
            #[cfg(target_os = "linux")]
            Ok(w) => crate::engine::care(&w, false, move || {
                close(&app);
                if let Some(main) = app.get_webview_window("main") {
                    crate::say(main.as_ref(), "Esta loja não funciona dentro do Quanta. Abra no navegador e cole o link do produto.");
                }
            }),
            #[cfg(not(target_os = "linux"))]
            Ok(_) => {}
            Err(e) => eprintln!("loja: {e}"),
        }
    });
    Some(())
}

/// What the bar asks.
fn asked(app: &AppHandle, what: &str, typed: Option<String>) {
    let Some(window) = app.get_webview_window(LABEL) else { return };
    match what {
        "/quanta" => show_quanta(app),
        "/adicionar" => {
            #[cfg(target_os = "windows")]
            {
                let w = window.clone();
                tauri::async_runtime::spawn(async move {
                    let rest = |ms| tokio::time::sleep(std::time::Duration::from_millis(ms));
                    crate::engine_windows::widen(&w).await;
                    rest(500).await;
                    tell(&w, &json!({"hide": true}));
                    rest(1900).await;
                    let shot = crate::engine_windows::picture(&w).await;
                    tell(&w, &json!({"hide": false}));
                    hand(&w, typed, shot);
                });
            }
            #[cfg(target_os = "linux")]
            {
                let w = window.clone();
                tauri::async_runtime::spawn(async move {
                    let rest = |ms| tokio::time::sleep(std::time::Duration::from_millis(ms));
                    // the page as on a large screen, whatever the size of the window; then the bar steps aside and the page runs down and up, so its pictures load
                    crate::engine::widen(&w);
                    rest(500).await;
                    tell(&w, &json!({"hide": true}));
                    rest(1900).await;
                    let back = w.clone();
                    crate::engine::picture(&w, move |shot| {
                        tell(&back, &json!({"hide": false}));
                        hand(&back, typed, shot);
                    });
                });
            }
            #[cfg(not(any(target_os = "linux", target_os = "windows")))]
            hand(&window, typed, None);
        }
        _ => {}
    }
}

/// The page goes to Quanta's page, in the main window.
fn hand(window: &WebviewWindow, typed: Option<String>, shot: Option<String>) {
    let app = window.app_handle().clone();
    let _ = window.eval_with_callback(READ, move |page| {
        // WebKit gives the text itself as JSON; WebView2 the same
        let page: Value = serde_json::from_str(&page).unwrap_or_default();
        let target = app.state::<Store>().0.lock().unwrap().target.clone();
        let message = json!({"url": page["url"], "html": page["html"], "price": typed, "shot": shot, "target": target});
        let a = app.clone();
        let Some(main) = app.get_webview_window("main") else { return };
        let _ = main.eval_with_callback(format!("window.quantaStore&&quantaStore.take?(quantaStore.take({message}),1):0"), move |ok| {
            if ok.trim() != "1" {
                if let Some(w) = a.get_webview_window(LABEL) {
                    tell(&w, &json!({"ok": false, "text": "Abra o Quanta na outra janela e entre na sua conta."}));
                }
            }
        });
    });
}

/// `quanta-app:loja-diz?d={ok, text, ask}`: how it went, shown in the bar.
pub fn answer(app: &AppHandle, url: &Url) -> Option<()> {
    tell(&app.get_webview_window(LABEL)?, &serde_json::from_str(&detail(url)?).ok()?);
    Some(())
}

fn tell(window: &WebviewWindow, what: &Value) {
    let word = window.app_handle().state::<Store>().0.lock().unwrap().word.clone();
    let _ = window.eval(format!("document.dispatchEvent(new CustomEvent('{word}',{{detail:{what}}}))"));
}

fn show_quanta(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.show();
        let _ = w.unminimize();
        let _ = w.set_focus();
    }
}

pub fn close(app: &AppHandle) {
    if let Some(w) = app.get_webview_window(LABEL) {
        let _ = w.close();
    }
}

/// The page as it is being seen, without its programs: the proof has to open by itself later. And without its top, where stores
/// write the name and the address of who is logged in: the proofs go in the documents of the purchase.
const READ: &str = r#"(()=>{const d=document.documentElement.cloneNode(true);
d.querySelectorAll('script:not([type*="ld+json"]),iframe,link[rel=preload],link[rel=modulepreload],quanta-barra').forEach(e=>e.remove());
d.querySelectorAll('header,nav,[role=banner]').forEach(e=>{if(!e.closest('main,article')&&!e.querySelector('h1,[itemprop]'))e.remove()});
d.querySelectorAll('input').forEach(e=>e.removeAttribute('value'));
const h=d.querySelector('head');if(h&&!h.querySelector('base')){const b=document.createElement('base');b.href=document.baseURI;h.prepend(b)}
return{url:location.href,html:'<!DOCTYPE html>'+d.outerHTML}})()"#;
