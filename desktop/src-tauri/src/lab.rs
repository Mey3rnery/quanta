//! Whose Quanta this window shows: the one of this computer (which may be the lab's hub) or the one of a hub somewhere else.
//! The first page (ui/index.html) asks `how` things are and draws that; the others are Quanta's own, from http://localhost.
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use quanta_link::{self as link, Home, News, Search};
use serde::Serialize;
use tauri::async_runtime::{spawn, JoinHandle};
use tauri::{AppHandle, Manager, Url, Webview, WebviewWindow};

/// The own server's port too (it is off now): a link to a page copied on one device opens on the others.
const DOOR: u16 = 8642;

#[derive(Default, Clone, Copy, Serialize, PartialEq)]
#[serde(rename_all = "lowercase")]
enum View {
    #[default]
    Opening,
    Choose,
    Looking,
    Refused,
    Failed,
}

#[derive(Default)]
pub struct Lab {
    view: Mutex<View>,
    search: tokio::sync::Mutex<Option<Search>>,
    tasks: Mutex<Vec<JoinHandle<()>>>,
    hub: AtomicBool,
}

impl Lab {
    fn show(&self, v: View) {
        *self.view.lock().unwrap() = v;
    }
    fn stop_tasks(&self) {
        self.tasks.lock().unwrap().drain(..).for_each(|t| t.abort());
    }
}

pub fn is_hub(app: &AppHandle) -> bool {
    app.state::<Lab>().hub.load(Ordering::Relaxed)
}

fn data(app: &AppHandle) -> PathBuf {
    app.path().app_data_dir().unwrap_or_default()
}
fn home_file(app: &AppHandle) -> PathBuf {
    data(app).join("hub-do-laboratorio.json")
}
fn device_key(app: &AppHandle) -> link::Result<link::SecretKey> {
    link::own_key(&data(app).join("aparelho.key"))
}
fn window(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window("main")
}
fn go(app: &AppHandle, url: &str) {
    if let (Some(w), Ok(url)) = (window(app), url.parse()) {
        let _ = w.navigate(url);
    }
}
fn first_page(app: &AppHandle, v: View) {
    app.state::<Lab>().show(v);
    go(app, if cfg!(any(windows, target_os = "android")) { "http://tauri.localhost/index.html" } else { "tauri://localhost/index.html" });
}
fn is_first_page(url: &Url) -> bool {
    url.scheme() == "tauri" || url.host_str() == Some("tauri.localhost")
}

/// When the app opens: where it was before, or the question if it is new here.
pub fn begin(app: AppHandle) {
    if let Some(home) = Home::load(&home_file(&app)) {
        visit(app, home, None);
    } else if data(&app).join("quanta.sqlite3").exists() {
        own(app);
    } else {
        app.state::<Lab>().show(View::Choose);
        search(app);
    }
}

// ---------------------------------------------------------------- this computer's own Quanta

fn own(app: AppHandle) {
    let lab = app.state::<Lab>();
    lab.show(View::Opening);
    let Some((port, key)) = crate::start_server(&app) else { return lab.show(View::Failed) };
    let (a, k) = (app.clone(), key);
    lab.tasks.lock().unwrap().push(spawn(async move {
        let since = Instant::now();
        while !tokio::task::spawn_blocking(move || crate::healthy("127.0.0.1", port)).await.unwrap_or(false) {
            if since.elapsed() > Duration::from_secs(90) {
                return a.state::<Lab>().show(View::Failed);
            }
            tokio::time::sleep(Duration::from_millis(100)).await;
        }
        go(&a, &format!("http://localhost:{port}/?app=hub"));
        let b = a.clone();
        link::hub(port, k, data(&a).join("hub.key"), move |on| {
            if b.state::<Lab>().hub.swap(on, Ordering::Relaxed) != on || on {
                #[cfg(any(windows, target_os = "linux"))]
                open_with_the_computer(on);
            }
            // opened with the computer only to be the hub, and it isn't any more
            if !on && std::env::args().any(|x| x == "--fundo") && !window(&b).is_some_and(|w| w.is_visible().unwrap_or(true)) {
                b.exit(0);
            }
        })
        .await;
    }));
}

/// A hub is only useful while it is on: it opens by itself, without a window, when the person logs in.
#[cfg(target_os = "linux")]
fn open_with_the_computer(on: bool) -> Option<()> {
    let program = std::env::var("APPIMAGE").ok().or_else(|| Some(std::env::current_exe().ok()?.to_str()?.to_string()))?;
    let folder = std::env::var("XDG_CONFIG_HOME").map(PathBuf::from).or_else(|_| std::env::var("HOME").map(|h| PathBuf::from(h).join(".config"))).ok()?.join("autostart");
    let file = folder.join("quanta-desktop.desktop");
    if !on {
        return std::fs::remove_file(file).ok();
    }
    if program.contains(['"', '\\', '`', '$', '%', '\n']) {
        return None;
    }
    let entry = format!("[Desktop Entry]\nType=Application\nName=Quanta\nComment=Hub do laboratório\nExec=\"{program}\" --fundo\nIcon=quanta-desktop\nTerminal=false\n");
    if std::fs::read_to_string(&file).ok().as_deref() != Some(&entry) {
        std::fs::create_dir_all(&folder).ok()?;
        std::fs::write(file, entry).ok()?;
    }
    Some(())
}

#[cfg(windows)]
fn open_with_the_computer(on: bool) -> Option<()> {
    let key = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run";
    let mut c = std::process::Command::new("reg");
    if on {
        c.args(["add", key, "/v", "Quanta", "/t", "REG_SZ", "/f", "/d", &format!("\"{}\" --fundo", std::env::current_exe().ok()?.display())]);
    } else {
        c.args(["delete", key, "/v", "Quanta", "/f"]);
    }
    crate::quiet(&mut c).output().ok().map(|_| ())
}

// ---------------------------------------------------------------- the hub's, from here

fn visit(app: AppHandle, home: Home, ticket: Option<String>) {
    let lab = app.state::<Lab>();
    lab.stop_tasks();
    lab.show(View::Looking);
    let Ok(key) = device_key(&app) else { return lab.show(View::Failed) };
    let (a, ticket) = (app.clone(), Mutex::new(ticket));
    lab.tasks.lock().unwrap().push(spawn(link::follow(key, home, home_file(&app), DOOR, move |news| {
        let here = window(&a).and_then(|w| w.url().ok()).is_none_or(|u| is_first_page(&u));
        match news {
            News::Connected(port) if here => go(&a, &match ticket.lock().unwrap().take() {
                Some(t) => format!("http://localhost:{port}/join?app=device&ticket={t}"),
                None => format!("http://localhost:{port}/?app=device"),
            }),
            News::Refused => first_page(&a, View::Refused),
            News::Looking if here => a.state::<Lab>().show(View::Looking),
            News::Failed(e) => {
                eprintln!("hub: {e}");
                first_page(&a, View::Failed);
            }
            _ => {} // Quanta's page is open: it waits, and says so if something is asked of it
        }
    })));
}

// ---------------------------------------------------------------- the first page

fn search(app: AppHandle) {
    spawn(async move {
        let lab = app.state::<Lab>();
        let mut s = lab.search.lock().await;
        if s.is_none() {
            if let Ok(key) = device_key(&app) {
                *s = Search::start(key).await.ok();
            }
        }
    });
}

/// Only the first page may ask for these; the hub's pages come from outside.
fn allowed(page: &Webview) -> Result<(), String> {
    if page.url().is_ok_and(|u| is_first_page(&u)) { Ok(()) } else { Err("não permitido".into()) }
}

#[tauri::command]
pub async fn how(app: AppHandle, page: Webview) -> Result<serde_json::Value, String> {
    allowed(&page)?;
    let lab = app.state::<Lab>();
    let view = *lab.view.lock().unwrap();
    let hubs = if view == View::Choose { lab.search.lock().await.as_ref().map(Search::list) } else { None };
    let home = Home::load(&home_file(&app));
    Ok(serde_json::json!({"view": view, "hubs": hubs.unwrap_or_default(), "lab": home.as_ref().map(|h| h.name.clone()),
        "back": home.is_some() || data(&app).join("quanta.sqlite3").exists()}))
}

async fn stop_search(app: &AppHandle) {
    if let Some(s) = app.state::<Lab>().search.lock().await.take() {
        s.stop().await;
    }
}

/// "Use this computer": its own Quanta. Leaving a hub only forgets it; nothing is deleted on either side.
#[tauri::command]
pub async fn here(app: AppHandle, page: Webview) -> Result<(), String> {
    allowed(&page)?;
    stop_search(&app).await;
    let lab = app.state::<Lab>();
    lab.stop_tasks();
    let _ = std::fs::remove_file(home_file(&app));
    let a = app.clone();
    let _ = tokio::task::spawn_blocking(move || crate::stop_server(&a)).await;
    own(app);
    Ok(())
}

/// "Enter a lab": with the code (and the hub chosen from the list) or the whole link.
#[tauri::command]
pub async fn enter(app: AppHandle, page: Webview, hub: Option<String>, text: String) -> Result<(), String> {
    allowed(&page)?;
    let (from_link, code, away) = link::read_invite(&text);
    let hub = match from_link {
        Some(h) => h,
        None => hub.and_then(|h| h.parse().ok()).ok_or("escolha o hub na lista, ou cole o link inteiro do convite")?,
    };
    let key = device_key(&app).map_err(|e| e.to_string())?;
    stop_search(&app).await;
    let name = device_name();
    let done = link::pair(key, hub, &code, &name, away).await;
    let (home, ticket) = match done {
        Ok(x) => x,
        Err(e) => {
            search(app);
            return Err(e.to_string());
        }
    };
    home.save(&home_file(&app)).map_err(|e| e.to_string())?;
    let a = app.clone();
    app.state::<Lab>().stop_tasks();
    app.state::<Lab>().hub.store(false, Ordering::Relaxed);
    #[cfg(any(windows, target_os = "linux"))]
    open_with_the_computer(false);
    let _ = tokio::task::spawn_blocking(move || crate::stop_server(&a)).await;
    visit(app, home, Some(ticket));
    Ok(())
}

/// Gave up choosing: back to where it was.
#[tauri::command]
pub async fn back(app: AppHandle, page: Webview) -> Result<(), String> {
    allowed(&page)?;
    stop_search(&app).await;
    app.state::<Lab>().stop_tasks();
    let a = app.clone();
    let _ = tokio::task::spawn_blocking(move || crate::stop_server(&a)).await;
    begin(app);
    Ok(())
}

/// What Quanta's pages may ask of the window, as links: `quanta-app:trocar` (another lab) and `quanta-app:sair` (turn it all off);
/// `quanta-app:loja` and `quanta-app:loja-diz` are the store window (store.rs).
pub fn navigation(app: &AppHandle, url: &Url) -> bool {
    if url.scheme() != "quanta-app" {
        return true;
    }
    match url.path() {
        "trocar" => {
            let app = app.clone();
            spawn(async move {
                first_page(&app, View::Choose);
                search(app);
            });
        }
        "sair" => app.exit(0),
        "loja" => drop(crate::store::open(app, url)),
        "loja-diz" => drop(crate::store::answer(app, url)),
        _ => {}
    }
    false
}

fn device_name() -> String {
    let host = std::fs::read_to_string("/etc/hostname").ok().or_else(|| std::env::var("COMPUTERNAME").ok()).unwrap_or_default();
    let host = host.trim();
    if host.is_empty() { "Computador".into() } else { host.chars().take(80).collect() }
}
