// The desktop app: a window of its own that turns its own server on and off. The installer (desktop/build.py) puts Python and
// Quanta beside it. It can also be a door to the lab's hub, another computer (lab.rs). QUANTA_URL opens another server instead (a demo, the lab's hub); QUANTA_SERVER changes the program that serves.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod lab;
#[cfg(target_os = "linux")]
mod engine;
#[cfg(target_os = "windows")]
mod engine_windows;
#[cfg(target_os = "linux")]
mod pen;
mod store;

use std::io::{Read, Write};
use std::path::PathBuf;
use std::net::{Ipv4Addr, TcpListener, TcpStream};
use std::process::{Child, Command};
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::webview::{DownloadEvent, NewWindowResponse};
use tauri::{Manager, RunEvent, WindowEvent, Webview, WebviewUrl, WebviewWindowBuilder};

pub struct Server(Mutex<Option<Child>>);

/// Turns this computer's own server on; `None` when it can't. Returns its port and the key the two of them share.
pub fn start_server(app: &tauri::AppHandle) -> Option<(u16, String)> {
    let data = app.path().app_data_dir().ok()?;
    std::fs::create_dir_all(&data).ok()?;
    let port = port();
    let key: String = quanta_link::random_text();
    let log = std::fs::File::create(data.join("servidor.log")).ok()?;
    let mut command = server(app.path().resource_dir().ok());
    #[cfg(target_os = "linux")]
    die_with_us(&mut command);
    #[cfg(windows)]
    {
        // no black window; and it stops by itself when this pipe closes, which happens even if the app is killed (cli.py)
        quiet(&mut command);
        command.stdin(std::process::Stdio::piped()).env("QUANTA_STOP_WITH_STDIN", "1");
    }
    let child = command
        .env_remove("LD_LIBRARY_PATH")
        .args(["serve", "--port", &port.to_string()])
        .env("QUANTA_DATA_DIR", &data)
        .env("QUANTA_PUBLIC_URL", format!("http://localhost:{port}"))
        .env("QUANTA_APP_KEY", &key)
        .stdout(log.try_clone().ok()?)
        .stderr(log)
        .spawn()
        .ok()?;
    *app.state::<Server>().0.lock().unwrap() = Some(child);
    Some((port, key))
}

pub fn stop_server(app: &tauri::AppHandle) {
    let child = app.state::<Server>().0.lock().unwrap().take();
    if let Some(child) = child {
        stop(child);
    }
}

/// The same port every time, so the window keeps its login; another one when it is taken.
fn port() -> u16 {
    [8642, 0].iter().find_map(|p| TcpListener::bind((Ipv4Addr::LOCALHOST, *p)).ok()?.local_addr().ok()).map_or(8642, |a| a.port())
}

pub fn healthy(host: &str, port: u16) -> bool {
    let Ok(mut s) = TcpStream::connect((host, port)) else { return false };
    let _ = s.set_read_timeout(Some(Duration::from_secs(2)));
    let mut out = [0u8; 12];
    s.write_all(b"GET /api/health HTTP/1.0\r\nHost: localhost\r\n\r\n").is_ok() && s.read_exact(&mut out).is_ok() && out.ends_with(b"200")
}

/// Where a download goes: the person's downloads folder, never over a file that is already there.
fn place(folder: PathBuf, name: &str) -> PathBuf {
    let (stem, ext) = name.rsplit_once('.').map_or((name, String::new()), |(a, b)| (a, format!(".{b}")));
    (1..).map(|n| folder.join(if n == 1 { name.to_string() } else { format!("{stem} ({n}){ext}") })).find(|p| !p.exists()).unwrap()
}

/// A browser shows its downloads; here the page itself has to say where the file went.
pub fn say(page: &Webview, text: &str) {
    let _ = page.eval(format!(
        "(()=>{{const e=document.createElement('div');e.textContent={};e.style.cssText='position:fixed;left:50%;bottom:24px;\
         transform:translateX(-50%);z-index:9999;padding:10px 18px;border-radius:10px;background:#222;color:#fff;font:15px system-ui;\
         box-shadow:0 4px 18px #0005';document.body.append(e);setTimeout(()=>e.remove(),6000)}})()",
        serde_json::to_string(text).unwrap()
    ));
}

/// The program that serves: QUANTA_SERVER, the one that comes with the app, or the one of this repository (development).
fn server(resources: Option<PathBuf>) -> Command {
    if let Ok(program) = std::env::var("QUANTA_SERVER") {
        return Command::new(program);
    }
    let inside = if cfg!(windows) { "server/python.exe" } else { "server/bin/python3" };
    if let Some(python) = resources.map(|r| r.join(inside)).filter(|p| p.exists()) {
        let mut c = Command::new(python);
        c.args(["-I", "-X", "utf8", "-m", "quanta.cli"]); // -I: nothing of this computer's own Python gets in
        return c;
    }
    Command::new(concat!(env!("CARGO_MANIFEST_DIR"), "/../../.venv/bin/quanta"))
}

#[cfg(windows)]
pub fn quiet(c: &mut Command) -> &mut Command {
    std::os::windows::process::CommandExt::creation_flags(c, 0x0800_0000) // CREATE_NO_WINDOW
}

/// Closed with the app, even if the app is killed.
#[cfg(target_os = "linux")]
fn die_with_us(c: &mut Command) {
    use std::os::unix::process::CommandExt;
    unsafe {
        c.pre_exec(|| {
            libc::prctl(libc::PR_SET_PDEATHSIG, libc::SIGTERM);
            Ok(())
        });
    }
}

/// Gives the server a moment to finish what it is saving.
fn stop(mut child: Child) {
    #[cfg(unix)]
    unsafe {
        libc::kill(child.id() as i32, libc::SIGTERM);
    }
    drop(child.stdin.take()); // the same, on Windows
    let since = Instant::now();
    while since.elapsed() < Duration::from_secs(3) {
        if !matches!(child.try_wait(), Ok(None)) {
            return;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    let _ = child.kill();
    let _ = child.wait();
}

/// A single file (.AppImage) has no installer: it puts itself in the menu of programs, and again if it is moved.
#[cfg(target_os = "linux")]
fn into_the_menu() -> Option<()> {
    let file = std::env::var("APPIMAGE").ok()?;
    if file.contains(['"', '\\', '`', '$', '%', '\n']) {
        return None;
    }
    let home = std::env::var("XDG_DATA_HOME").map(PathBuf::from).or_else(|_| std::env::var("HOME").map(|h| PathBuf::from(h).join(".local/share"))).ok()?;
    let (menu, icons) = (home.join("applications"), home.join("icons/hicolor/512x512/apps"));
    std::fs::create_dir_all(&menu).ok()?;
    std::fs::create_dir_all(&icons).ok()?;
    std::fs::write(icons.join("quanta-desktop.png"), include_bytes!("../icons/icon.png")).ok()?;
    let entry = format!("[Desktop Entry]\nType=Application\nName=Quanta\nComment=Caderno e gestor de laboratório\nExec=\"{file}\"\nIcon=quanta-desktop\n\
        Categories=Science;Education;\nStartupWMClass=quanta-desktop\nTerminal=false\n");
    let place = menu.join("quanta-desktop.desktop");
    if std::fs::read_to_string(&place).ok().as_deref() != Some(&entry) {
        std::fs::write(place, entry).ok()?;
    }
    Some(())
}

fn main() {
    let pen = std::env::args().any(|a| a == "--caneta");
    let mut app = tauri::Builder::default();
    if !pen && std::env::var("QUANTA_URL").is_err() {
        // two servers over the same data would get in each other's way: the second time, just show the window
        app = app.plugin(tauri_plugin_single_instance::init(|app, args, _| {
            if args.iter().any(|a| a == "--fundo") {
                return;
            }
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.show();
                let _ = w.unminimize();
                let _ = w.set_focus();
            }
        }));
    }
    let app = app
        .manage(Server(Mutex::new(None)))
        .manage(lab::Lab::default())
        .manage(store::Store::default())
        .invoke_handler(tauri::generate_handler![lab::how, lab::here, lab::enter, lab::back])
        .on_window_event(|window, event| {
            // the hub goes on working for the others with its window closed
            if window.label() != "main" {
                return;
            }
            if let WindowEvent::CloseRequested { api, .. } = event {
                store::close(window.app_handle());
                if lab::is_hub(window.app_handle()) {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .setup(move |app| {
            #[cfg(target_os = "linux")]
            into_the_menu();
            let handle = app.handle().clone();
            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App(if pen { "caneta.html" } else { "index.html" }.into()))
                .title("Quanta")
                .inner_size(1280.0, 820.0)
                .visible(!std::env::args().any(|a| a == "--fundo")) // opened with the computer, only to be the hub
                .on_navigation({
                    let app = app.handle().clone();
                    move |url| lab::navigation(&app, url)
                })
                .initialization_script(if cfg!(target_os = "linux") { include_str!("pen.js") } else { "" })
                .initialization_script(if cfg!(any(target_os = "linux", target_os = "windows")) { "window.quantaStore={shots:1}" } else { "window.quantaStore={}" }) // the pages see that this app opens stores
                // a link that asks for another window: the app's own opens here, the rest in the person's browser
                .on_new_window(move |url, _| {
                    let window = handle.get_webview_window("main");
                    let here = window.as_ref().and_then(|w| w.url().ok()).is_some_and(|u| u.origin() == url.origin());
                    if here {
                        let _ = window.unwrap().navigate(url);
                    } else if matches!(url.scheme(), "http" | "https" | "mailto") {
                        let _ = open::that_detached(url.as_str());
                    }
                    NewWindowResponse::Deny
                })
                .on_download(|page, event| {
                    match event {
                        DownloadEvent::Requested { destination, .. } => {
                            let name = destination.file_name().map_or("arquivo".into(), |n| n.to_string_lossy().into_owned());
                            let folder = page.path().download_dir().or_else(|_| page.path().home_dir());
                            if let Ok(folder) = folder {
                                let _ = std::fs::create_dir_all(&folder);
                                *destination = place(folder, &name);
                            }
                        }
                        DownloadEvent::Finished { path, success, .. } => {
                            let to = path.map(|p| p.display().to_string()).unwrap_or_default();
                            say(&page, &if success { format!("Baixado: {to}") } else { "O arquivo não pôde ser baixado.".into() });
                        }
                        _ => {}
                    }
                    true
                })
                .build()?;
            #[cfg(target_os = "linux")]
            {
                pen::give(&window);
                engine::care(&window, true, || {});
            }
            if pen {
                return Ok(());
            }
            if let Ok(url) = std::env::var("QUANTA_URL") {
                let url: tauri::Url = url.parse()?;
                // https would need a certificate check here: the page itself does it
                if url.scheme() != "http" {
                    window.navigate(url)?;
                    return Ok(());
                }
                std::thread::spawn(move || {
                    let (host, port) = (url.host_str().unwrap_or("localhost").to_string(), url.port().unwrap_or(80));
                    while !healthy(&host, port) {
                        let shown = serde_json::to_string(url.as_str()).unwrap();
                        if window.eval(format!("off({shown})")).is_err() {
                            return; // the window was closed
                        }
                        std::thread::sleep(Duration::from_millis(700));
                    }
                    let _ = window.navigate(url);
                });
                return Ok(());
            }
            // the same without the desktop's help (no session bus): whoever came first keeps the data
            let data = app.path().app_data_dir()?;
            std::fs::create_dir_all(&data)?;
            let lock = std::fs::File::create(data.join("aberto.lock"))?;
            if matches!(lock.try_lock(), Err(std::fs::TryLockError::WouldBlock)) {
                eprintln!("O Quanta já está aberto neste computador.");
                std::process::exit(1);
            }
            app.manage(lock);
            lab::begin(app.handle().clone());
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("não foi possível abrir a janela do Quanta");
    app.run(|app, event| {
        if let RunEvent::Exit = event {
            stop_server(app);
        }
    });
}
