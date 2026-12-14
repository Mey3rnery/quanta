//! What the Android app asks of the hub link (java/.../Link.java). The phone is always a guest: it never keeps the lab's data.
//! Nothing here may panic into Java, so every answer is a plain text (JSON).
use std::path::PathBuf;
use std::sync::{Mutex, OnceLock};

use jni::objects::{JClass, JObject, JString};
use jni::sys::jstring;
use jni::JNIEnv;
use quanta_link::{self as link, Home, News, Search};
use serde_json::{json, Value};
use tokio::runtime::Runtime;
use tokio::task::JoinHandle;

const DOOR: u16 = 8642;

struct App {
    folder: PathBuf,
    rt: Runtime,
    /// choose, looking, refused, failed or connected
    view: Mutex<&'static str>,
    port: Mutex<u16>,
    ticket: Mutex<Option<String>>,
    search: tokio::sync::Mutex<Option<Search>>,
    door: Mutex<Option<JoinHandle<()>>>,
}

static APP: OnceLock<App> = OnceLock::new();

impl App {
    fn home_file(&self) -> PathBuf {
        self.folder.join("hub-do-laboratorio.json")
    }
    fn key(&self) -> link::Result<link::SecretKey> {
        link::own_key(&self.folder.join("aparelho.key"))
    }
    fn show(&self, v: &'static str) {
        *self.view.lock().unwrap() = v;
    }
    fn close_door(&self) {
        if let Some(t) = self.door.lock().unwrap().take() {
            t.abort();
        }
    }

    fn begin(&'static self) {
        match Home::load(&self.home_file()) {
            Some(home) => self.visit(home),
            None => self.choose(),
        }
    }

    fn choose(&'static self) {
        self.close_door();
        self.show("choose");
        self.rt.spawn(async move {
            let mut s = self.search.lock().await;
            if s.is_none() {
                if let Ok(key) = self.key() {
                    *s = Search::start(key).await.ok();
                }
            }
        });
    }

    fn visit(&'static self, home: Home) {
        self.close_door();
        self.show("looking");
        let Ok(key) = self.key() else { return self.show("failed") };
        *self.door.lock().unwrap() = Some(self.rt.spawn(link::follow(key, home, self.home_file(), DOOR, move |news| match news {
            News::Connected(port) => {
                *self.port.lock().unwrap() = port;
                self.show("connected");
            }
            News::Looking => self.show("looking"),
            News::Refused => self.show("refused"),
            News::Failed(_) => self.show("failed"),
        })));
    }

    async fn stop_search(&self) {
        if let Some(s) = self.search.lock().await.take() {
            s.stop().await;
        }
    }

    async fn enter(&'static self, hub: &str, text: &str, device: &str) -> Result<(), String> {
        let (from_link, code, outside) = link::read_invite(text);
        let hub = from_link.or_else(|| hub.parse().ok()).ok_or("escolha o hub na lista, leia o QR ou cole o link do convite")?;
        let key = self.key().map_err(|e| e.to_string())?;
        self.stop_search().await;
        match link::pair(key, hub, &code, device, outside).await {
            Ok((home, ticket)) => {
                home.save(&self.home_file()).map_err(|e| e.to_string())?;
                *self.ticket.lock().unwrap() = Some(ticket);
                self.visit(home);
                Ok(())
            }
            Err(e) => {
                self.choose();
                Err(e.to_string())
            }
        }
    }

    /// `take`: the first page is the one asking, and will open the address it gets (the ticket only works once).
    fn how(&self, take: bool) -> Value {
        let view = *self.view.lock().unwrap();
        let hubs = if view == "choose" { self.search.try_lock().ok().and_then(|s| s.as_ref().map(Search::list)) } else { None };
        let home = Home::load(&self.home_file());
        let url = (view == "connected" && take).then(|| {
            let port = *self.port.lock().unwrap();
            match self.ticket.lock().unwrap().take() {
                Some(t) => format!("http://localhost:{port}/join?app=device&ticket={t}"),
                None => format!("http://localhost:{port}/?app=device"),
            }
        });
        json!({"view": view, "hubs": hubs.unwrap_or_default(), "lab": home.as_ref().map(|h| h.name.clone()), "back": home.is_some(), "url": url, "port": *self.port.lock().unwrap()})
    }
}

fn text(env: &mut JNIEnv, s: &JString) -> String {
    env.get_string(s).map(Into::into).unwrap_or_default()
}

/// Once, when the app opens. `folder` is the app's private one.
#[no_mangle]
pub extern "system" fn Java_io_github_mey3rnery_quanta_Link_start(mut env: JNIEnv, _: JClass, context: JObject, folder: JString) {
    if APP.get().is_some() {
        return;
    }
    let folder = PathBuf::from(text(&mut env, &folder));
    let (Ok(vm), Ok(context), Ok(rt)) = (env.get_java_vm(), env.new_global_ref(context), Runtime::new()) else { return };
    // iroh asks Android for the networks through this; it lives as long as the app
    unsafe { ndk_context::initialize_android_context(vm.get_java_vm_pointer().cast(), context.as_obj().as_raw().cast()) };
    std::mem::forget(context);
    let app = App { folder, rt, view: Mutex::new("looking"), port: Mutex::new(DOOR), ticket: Default::default(), search: Default::default(), door: Default::default() };
    if APP.set(app).is_ok() {
        APP.get().unwrap().begin();
    }
}

/// One question from the app. The answer is {"ok": ...} or {"error": "..."}.
#[no_mangle]
pub extern "system" fn Java_io_github_mey3rnery_quanta_Link_ask(mut env: JNIEnv, _: JClass, what: JString, hub: JString, said: JString, device: JString) -> jstring {
    let [what, hub, said, device] = [&what, &hub, &said, &device].map(|s| text(&mut env, s));
    let out = std::panic::catch_unwind(|| {
        let Some(app) = APP.get() else { return json!({"error": "o aplicativo ainda está abrindo"}) };
        match what.as_str() {
            "how" => json!({"ok": app.how(true)}),
            "state" => json!({"ok": app.how(false)}),
            "enter" => match app.rt.block_on(app.enter(&hub, &said, &device)) {
                Ok(()) => json!({"ok": true}),
                Err(e) => json!({"error": e}),
            },
            "choose" => {
                app.choose();
                json!({"ok": true})
            }
            "back" => {
                app.rt.block_on(app.stop_search());
                app.begin();
                json!({"ok": true})
            }
            _ => json!({"error": "?"}),
        }
    })
    .unwrap_or_else(|_| json!({"error": "algo deu errado; feche e abra o aplicativo"}));
    env.new_string(out.to_string()).map_or(std::ptr::null_mut(), |s| s.into_raw())
}
