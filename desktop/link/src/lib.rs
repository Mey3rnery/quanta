//! The link between a device and the lab's hub. Every device has a key of its own; the hub only lets in the keys it knows, and a
//! new one gets in with a code shown on the hub. What travels is plain HTTP inside an encrypted connection (QUIC, iroh), so the
//! screens on the device open `http://localhost` and nothing else in Quanta has to know about it.
//!
//! Same network: found by mDNS, no internet needed. Away from it (only when the lab turns it on): the public servers of iroh
//! tell the two sides where they are and pass the encrypted data along when they can't reach each other directly.
#[cfg(feature = "serial")]
mod serial;

use std::collections::{BTreeMap, HashSet};
use std::net::{Ipv4Addr, SocketAddr};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

pub use anyhow::Result;
use anyhow::{anyhow, bail, Context};
use hmac::{Hmac, Mac};
use iroh::address_lookup::{AddressLookup, EndpointData, EndpointInfo, UserData};
use iroh::endpoint::{presets, Connection, QuicTransportConfig, RecvStream, SendStream};
pub use iroh::SecretKey;
use iroh::{Endpoint, EndpointId, RelayMode};
use iroh_mdns_address_lookup::{DiscoveryEvent, MdnsAddressLookup};
use n0_future::StreamExt;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::watch;
use tokio::time::{sleep, timeout};

const USE: &[u8] = b"quanta/1";
const PAIR: &[u8] = b"quanta-pair/1";
/// Always this one on the hub, so a firewall can be told about it.
pub const PORT: u16 = 8643;
const REFUSED: u32 = 403;

// ---------------------------------------------------------------- keys and codes

/// The identity of this computer, made once. Only its owner can read the file.
pub fn own_key(file: &Path) -> Result<SecretKey> {
    if let Ok(b) = std::fs::read(file) {
        let b: [u8; 32] = b.try_into().map_err(|_| anyhow!("a chave em {} está estragada", file.display()))?;
        return Ok(SecretKey::from_bytes(&b));
    }
    let key = SecretKey::generate();
    if let Some(p) = file.parent() {
        std::fs::create_dir_all(p)?;
    }
    let mut how = std::fs::OpenOptions::new();
    how.write(true).create_new(true);
    #[cfg(unix)]
    std::os::unix::fs::OpenOptionsExt::mode(&mut how, 0o600);
    std::io::Write::write_all(&mut how.open(file)?, &key.to_bytes())?;
    Ok(key)
}

/// A key for the app and its own server to recognise each other.
pub fn random_text() -> String {
    SecretKey::generate().to_bytes().iter().map(|b| format!("{b:02x}")).collect()
}

/// "abcd efgh", "ABCD-EFGH": the same code. Letters that look like digits count as them.
fn tidy(code: &str) -> String {
    code.chars().filter(|c| c.is_ascii_alphanumeric()).map(|c| match c.to_ascii_uppercase() { 'O' => '0', 'I' | 'L' => '1', c => c }).collect()
}

/// Proof of knowing the code without sending it, tied to both keys: someone pretending to be the hub learns nothing useful.
/// The slow derivation keeps the short code safe from being guessed while it is valid.
fn proof(code: &str, who: &str, a: &EndpointId, b: &EndpointId) -> Result<String> {
    let mut key = [0u8; 32];
    scrypt::scrypt(tidy(code).as_bytes(), b"quanta-pair-1", &scrypt::Params::new(15, 8, 1, 32).map_err(|e| anyhow!("{e}"))?, &mut key).map_err(|e| anyhow!("{e}"))?;
    let mut m = Hmac::<sha2::Sha256>::new_from_slice(&key)?;
    m.update(format!("{who}|{a}|{b}").as_bytes());
    Ok(m.finalize().into_bytes().iter().map(|b| format!("{b:02x}")).collect())
}

/// What the person typed or scanned: a code, or the whole link ("quanta:<hub>:<code>"), which also works from outside the
/// network. A hub that only answers on its own network ends the link with ":rede", and nobody on the internet is asked about it.
/// Returns the hub, the code and whether to look for it outside.
pub fn read_invite(text: &str) -> (Option<EndpointId>, String, bool) {
    let parts: Vec<&str> = text.trim().split(':').collect();
    match parts[..] {
        ["quanta", hub, code] => (hub.parse().ok(), tidy(code), true),
        ["quanta", hub, code, "rede"] => (hub.parse().ok(), tidy(code), false),
        _ => (None, tidy(text), false),
    }
}

// ---------------------------------------------------------------- finding each other

/// mDNS that also tells the lab's name. It goes only here: the public servers never see it.
#[derive(Debug)]
struct Named(MdnsAddressLookup, Option<UserData>);

impl AddressLookup for Named {
    fn publish(&self, data: &EndpointData) {
        match &self.1 {
            Some(name) => self.0.publish(&data.clone().with_user_data(name.clone())),
            None => self.0.publish(data),
        }
    }
    fn resolve(&self, id: EndpointId) -> Option<n0_future::boxed::BoxStream<std::result::Result<iroh::address_lookup::Item, iroh::address_lookup::Error>>> {
        self.0.resolve(id)
    }
}

async fn endpoint(key: SecretKey, outside: bool, port: Option<u16>, alpns: Vec<Vec<u8>>, name: Option<&str>) -> Result<(Endpoint, MdnsAddressLookup)> {
    let make = |port: Option<u16>| -> Result<_> {
        let b = if outside { Endpoint::builder(presets::N0) } else { Endpoint::builder(presets::Minimal).relay_mode(RelayMode::Disabled) };
        // a side that vanished (power, cable) is noticed in seconds, so the screen says so instead of hanging
        let quiet = QuicTransportConfig::builder().max_idle_timeout(Some(Duration::from_secs(10).try_into()?)).keep_alive_interval(Duration::from_secs(3)).build();
        let b = b.transport_config(quiet).secret_key(key.clone()).alpns(alpns.clone());
        // for tests: as in a network that blocks every direct way
        let b = if std::env::var_os("QUANTA_LINK_RELAY_ONLY").is_some() { b.clear_ip_transports() } else { b };
        Ok(match port {
            Some(p) => b.bind_addr(SocketAddr::from((Ipv4Addr::UNSPECIFIED, p)))?,
            None => b,
        })
    };
    let ep = match make(port)?.bind().await {
        Ok(ep) => ep,
        Err(_) if port.is_some() => make(None)?.bind().await?, // somebody has the port: any other one
        Err(e) => return Err(e.into()),
    };
    let mdns = MdnsAddressLookup::builder().service_name("quanta").advertise(name.is_some()).build(ep.id())?;
    // at most 245 bytes
    let name = name.map(|n| n.chars().take(60).collect::<String>().try_into()).transpose().ok().flatten();
    ep.address_lookup()?.add(Named(mdns.clone(), name));
    Ok((ep, mdns))
}

#[derive(Clone, Debug, Serialize, PartialEq)]
pub struct Found {
    pub id: String,
    pub name: String,
}

// ---------------------------------------------------------------- the hub's side

/// One question to this computer's own server.
async fn ask(port: u16, path: &str, key: &str, body: Value) -> Result<Value> {
    let body = body.to_string();
    let mut s = TcpStream::connect((Ipv4Addr::LOCALHOST, port)).await?;
    s.write_all(format!("POST {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nX-Quanta-App: {key}\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{body}", body.len()).as_bytes()).await?;
    let mut out = Vec::new();
    timeout(Duration::from_secs(40), s.read_to_end(&mut out)).await??;
    let text = String::from_utf8_lossy(&out);
    let (head, body) = text.split_once("\r\n\r\n").context("resposta incompleta")?;
    let v: Value = serde_json::from_str(body).unwrap_or(Value::Null);
    if !head.split(' ').nth(1).unwrap_or("").starts_with('2') {
        bail!("{}", v["detail"].as_str().unwrap_or("o servidor recusou"));
    }
    Ok(v)
}

#[derive(Deserialize, Clone, Debug, Default, PartialEq)]
struct Wanted {
    version: u64,
    on: bool,
    outside: bool,
    name: String,
    devices: HashSet<String>,
}

#[derive(Default)]
struct Guests(Mutex<BTreeMap<usize, (String, Connection)>>);

impl Guests {
    fn keys(&self) -> HashSet<String> {
        self.0.lock().unwrap().values().map(|(k, _)| k.clone()).collect()
    }
}

/// Follows what the person chose on the hub's page (on, from outside, devices removed) for as long as the app is open.
/// `told` hears whether the hub is on.
pub async fn hub(port: u16, app_key: String, key_file: PathBuf, told: impl Fn(bool)) {
    let (tx, rx) = watch::channel(Wanted::default());
    let guests = Arc::new(Guests::default());
    let mut running: Option<(Endpoint, bool, String)> = None;
    let mut error = String::new();
    loop {
        let asked = tx.borrow().version;
        // the public servers take a few seconds to answer; then say so without waiting for the next round
        let waiting = running.as_ref().is_some_and(|(ep, outside, _)| *outside && ep.addr().relay_urls().next().is_none());
        if waiting {
            sleep(Duration::from_secs(1)).await;
        }
        let mut status = json!({"version": if waiting { 0 } else { asked }, "connected": guests.keys(), "error": error});
        if let Some((ep, outside, _)) = &running {
            status["id"] = json!(ep.id().to_string());
            status["port"] = json!(ep.bound_sockets().iter().find(|a| a.is_ipv4()).map(|a| a.port()));
            status["reachable"] = json!(*outside && ep.addr().relay_urls().next().is_some());
        }
        let wanted: Wanted = match ask(port, "/api/hub/app/sync", &app_key, status).await.and_then(|v| Ok(serde_json::from_value(v)?)) {
            Ok(w) => w,
            Err(_) => {
                sleep(Duration::from_secs(1)).await;
                continue;
            }
        };
        tx.send_replace(wanted.clone());
        // a device that was removed loses the connection it has open, not only the next one
        guests.0.lock().unwrap().values().filter(|(k, _)| !wanted.devices.contains(k)).for_each(|(_, c)| c.close(REFUSED.into(), b"removido"));
        told(wanted.on);
        let same = running.as_ref().is_some_and(|(_, o, n)| wanted.on && *o == wanted.outside && *n == wanted.name);
        if same || (!wanted.on && running.is_none()) {
            continue;
        }
        if let Some((ep, ..)) = running.take() {
            ep.close().await;
        }
        error.clear();
        if wanted.on {
    let up = async {
                endpoint(own_key(&key_file)?, wanted.outside, Some(PORT), vec![USE.to_vec(), PAIR.to_vec()], Some(&wanted.name)).await
            };
            match up.await {
                Ok((ep, _)) => {
                    tokio::spawn(receive(ep.clone(), port, app_key.clone(), rx.clone(), guests.clone()));
                    running = Some((ep, wanted.outside, wanted.name.clone()));
                }
                Err(e) => {
                    error = format!("{e:#}");
                    sleep(Duration::from_secs(5)).await;
                }
            }
        }
        // answer at once with how it went
        tx.send_modify(|w| w.version = 0);
    }
}

async fn receive(ep: Endpoint, port: u16, app_key: String, wanted: watch::Receiver<Wanted>, guests: Arc<Guests>) {
    while let Some(incoming) = ep.accept().await {
        let (ep, app_key, wanted, guests) = (ep.clone(), app_key.clone(), wanted.clone(), guests.clone());
        tokio::spawn(async move {
            let Ok(Ok(c)) = timeout(Duration::from_secs(20), async { incoming.await }).await else { return };
            let who = c.remote_id().to_string();
            if c.alpn() == PAIR {
                let _ = timeout(Duration::from_secs(60), welcome(&ep, &c, port, &app_key)).await;
                return;
            }
            let known = || wanted.borrow().devices.contains(&who);
            // just accepted: the list arrives a moment later
            for _ in 0..20 {
                if known() { break }
                sleep(Duration::from_millis(100)).await;
            }
            if !known() {
                return c.close(REFUSED.into(), b"desconhecido");
            }
            let n = c.stable_id();
            guests.0.lock().unwrap().insert(n, (who, c.clone()));
            while let Ok((send, recv)) = c.accept_bi().await {
                tokio::spawn(async move {
                    if let Ok(s) = TcpStream::connect((Ipv4Addr::LOCALHOST, port)).await {
                        join(s, send, recv, false).await;
                    }
                });
            }
            guests.0.lock().unwrap().remove(&n);
        });
    }
}

/// A new device shows it knows the code; the server says whose it is.
async fn welcome(ep: &Endpoint, c: &Connection, port: u16, app_key: &str) -> Result<()> {
    let (mut send, mut recv) = c.accept_bi().await?;
    let mut said: Value = serde_json::from_slice(&recv.read_to_end(4096).await?)?;
    // the keys come from the connection, never from what the device says
    said["device"] = json!(c.remote_id().to_string());
    said["hub"] = json!(ep.id().to_string());
    let answer = ask(port, "/api/hub/app/pair", app_key, said).await.unwrap_or_else(|e| json!({"error": e.to_string()}));
    send.write_all(answer.to_string().as_bytes()).await?;
    send.finish()?;
    c.closed().await;
    Ok(())
}

/// Both ways until both sides are done. `explain`: the browser is on this side, so a hub that says nothing gets a page about it.
async fn join(s: TcpStream, mut send: SendStream, mut recv: RecvStream, explain: bool) {
    let _ = s.set_nodelay(true);
    let (mut from, mut to) = s.into_split();
    let asked = AtomicBool::new(false);
    let up = async {
        // an answer only makes sense to somebody who asked
        let mut first = vec![0u8; 16 * 1024];
        if let Ok(n @ 1..) = from.read(&mut first).await {
            asked.store(true, Ordering::Relaxed);
            if send.write_all(&first[..n]).await.is_ok() {
                let _ = tokio::io::copy(&mut from, &mut send).await;
            }
        }
        let _ = send.finish();
    };
    let down = async {
        let mut first = vec![0u8; 16 * 1024];
        match recv.read(&mut first).await {
            Ok(Some(n)) => {
                if to.write_all(&first[..n]).await.is_ok() {
                    let _ = tokio::io::copy(&mut recv, &mut to).await;
                }
            }
            Err(_) | Ok(None) if explain && asked.load(Ordering::Relaxed) => no_hub(&mut to).await,
            _ => {}
        }
        let _ = to.shutdown().await;
    };
    // what comes from the hub decides when it is over; a browser may leave its side open
    if explain {
        tokio::select! { _ = down => {}, _ = async { up.await; std::future::pending::<()>().await } => {} }
    } else {
        tokio::join!(up, down);
    }
}

// ---------------------------------------------------------------- the device's side

/// The hub this computer belongs to, as kept in `hub-do-laboratorio.json`.
#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Home {
    pub hub: String,
    pub name: String,
    #[serde(default)]
    pub outside: bool,
}

impl Home {
    pub fn load(file: &Path) -> Option<Self> {
        serde_json::from_slice(&std::fs::read(file).ok()?).ok()
    }
    pub fn save(&self, file: &Path) -> Result<()> {
        Ok(std::fs::write(file, serde_json::to_vec_pretty(self)?)?)
    }
}

/// Looks for hubs on the network and keeps the list up to date while it lives.
pub struct Search {
    ep: Endpoint,
    found: Arc<Mutex<BTreeMap<String, Found>>>,
}

impl Search {
    pub async fn start(key: SecretKey) -> Result<Self> {
        let (ep, mdns) = endpoint(key, false, None, vec![], None).await?;
        let found = Arc::new(Mutex::new(BTreeMap::new()));
        let (list, me) = (found.clone(), ep.id());
        let mut events = mdns.subscribe().await;
        tokio::spawn(async move {
            while let Some(e) = events.next().await {
                match e {
                    DiscoveryEvent::Discovered { endpoint_info, .. } if endpoint_info.endpoint_id != me => {
                        let EndpointInfo { endpoint_id, data, .. } = endpoint_info;
                        // only hubs tell a name
                        if let Some(name) = data.user_data().map(|u| u.to_string()) {
                            let id = endpoint_id.to_string();
                            list.lock().unwrap().insert(id.clone(), Found { id, name });
                        }
                    }
                    DiscoveryEvent::Expired { endpoint_id } => {
                        list.lock().unwrap().remove(&endpoint_id.to_string());
                    }
                    _ => {}
                }
            }
        });
        Ok(Self { ep, found })
    }

    pub fn list(&self) -> Vec<Found> {
        self.found.lock().unwrap().values().cloned().collect()
    }

    pub async fn stop(&self) {
        self.ep.close().await;
    }
}

/// Enters with a code. Returns the hub and a ticket, good once, that the first page turns into a login.
pub async fn pair(key: SecretKey, hub: EndpointId, code: &str, device: &str, outside: bool) -> Result<(Home, String)> {
    let (ep, _mdns) = endpoint(key, outside, None, vec![], None).await?;
    let out = async {
        let c = timeout(Duration::from_secs(25), ep.connect(hub, PAIR)).await.ok().and_then(|c| c.ok())
            .context("não consegui falar com o hub: confira se ele está ligado e na mesma rede")?;
        let (mut send, mut recv) = c.open_bi().await?;
        let (code, me) = (code.to_string(), ep.id());
        let theirs = tokio::task::spawn_blocking({ let code = code.clone(); move || proof(&code, "device", &me, &hub) }).await??;
        send.write_all(json!({"proof": theirs, "name": device}).to_string().as_bytes()).await?;
        send.finish()?;
        let v: Value = serde_json::from_slice(&timeout(Duration::from_secs(40), recv.read_to_end(4096)).await??)?;
        if let Some(e) = v["error"].as_str() {
            bail!("{e}");
        }
        // the hub also has to know the code: otherwise it is someone using its name
        if v["proof"].as_str() != Some(&proof(&code, "hub", &hub, &me)?) {
            bail!("este computador não provou que é o hub do laboratório; não entrei");
        }
        c.close(0u32.into(), b"ok");
        Ok((Home { hub: hub.to_string(), name: v["name"].as_str().unwrap_or("").into(), outside: v["outside"].as_bool().unwrap_or(false) },
            v["ticket"].as_str().context("o hub não respondeu direito")?.to_string()))
    }
    .await;
    ep.close().await;
    out
}

/// What the hub says about itself, through the door open on `port`.
pub async fn hello(port: u16) -> Result<Home> {
    let mut s = TcpStream::connect((Ipv4Addr::LOCALHOST, port)).await?;
    s.write_all(b"GET /api/hub/hello HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n").await?;
    let mut out = Vec::new();
    timeout(Duration::from_secs(20), s.read_to_end(&mut out)).await??;
    let text = String::from_utf8_lossy(&out);
    let v: Value = serde_json::from_str(text.split_once("\r\n\r\n").context("resposta incompleta")?.1)?;
    Ok(Home { hub: String::new(), name: v["name"].as_str().context("sem nome")?.into(), outside: v["outside"].as_bool().unwrap_or(false) })
}

#[derive(Clone, Debug, PartialEq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum State {
    Looking,
    Connected,
    /// The hub doesn't know this device (any more).
    Refused,
}

struct Door {
    ep: Endpoint,
    hub: EndpointId,
    open: tokio::sync::Mutex<Option<Connection>>,
    state: watch::Sender<State>,
}

impl Door {
    async fn connection(&self) -> Option<Connection> {
        let mut open = self.open.lock().await;
        if let Some(c) = open.as_ref().filter(|c| c.close_reason().is_none()) {
            return Some(c.clone());
        }
        let c = timeout(Duration::from_secs(12), self.ep.connect(self.hub, USE)).await.ok().and_then(|c| c.ok());
        *open = c.clone();
        c
    }

    /// Keeps the connection up and says how it is going.
    async fn watch(&self) {
        loop {
            if let Some(c) = self.connection().await {
                // the hub says no right after it answers
                let early = timeout(Duration::from_millis(2600), c.closed()).await;
                if early.is_err() {
                    self.state.send_replace(State::Connected);
                    c.closed().await;
                }
                let refused = matches!(c.close_reason(), Some(iroh::endpoint::ConnectionError::ApplicationClosed(a)) if a.error_code == REFUSED.into());
                self.state.send_replace(if refused { State::Refused } else { State::Looking });
            } else {
                self.state.send_if_modified(|s| *s != State::Refused && std::mem::replace(s, State::Looking) != State::Looking);
            }
            sleep(Duration::from_millis(if *self.state.borrow() == State::Refused { 10_000 } else { 1500 })).await;
        }
    }
}

/// How it is going, for the window to show.
#[derive(Clone, Debug, PartialEq)]
pub enum News {
    Looking,
    /// Quanta answers at http://localhost:<port>.
    Connected(u16),
    Refused,
    Failed(String),
}

/// Keeps a door to the hub open on this device, for as long as it is polled, and `file` (a `Home`) up to date. When the hub
/// starts or stops answering from outside its network, the door is made again.
pub async fn follow(key: SecretKey, mut home: Home, file: PathBuf, door: u16, told: impl Fn(News)) {
    loop {
        if let Err(e) = follow_once(&key, &mut home, &file, door, &told).await {
            return told(News::Failed(format!("{e:#}")));
        }
    }
}

async fn follow_once(key: &SecretKey, home: &mut Home, file: &Path, door: u16, told: &impl Fn(News)) -> Result<()> {
    let listener = match TcpListener::bind((Ipv4Addr::LOCALHOST, door)).await {
        Ok(l) => l,
        Err(_) => TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).await?,
    };
    let port = listener.local_addr()?.port();
    let (mut state, task) = visit(listener, key.clone(), home).await?;
    struct Closing(tokio::task::JoinHandle<()>);
    impl Drop for Closing {
        fn drop(&mut self) {
            self.0.abort();
        }
    }
    let _task = Closing(task);
    loop {
        let now = state.borrow_and_update().clone();
        match now {
            State::Connected => {
                told(News::Connected(port));
                if let Ok(new) = hello(port).await {
                    let changed = new.outside != home.outside;
                    if changed || new.name != home.name {
                        (home.name, home.outside) = (new.name, new.outside);
                        home.save(file)?;
                    }
                    if changed {
                        return Ok(());
                    }
                }
            }
            State::Refused => told(News::Refused),
            State::Looking => told(News::Looking),
        }
        state.changed().await?;
    }
}

const NO_HUB: &str = "<!doctype html><meta charset=utf-8><meta http-equiv=refresh content=4><title>quanta</title>\
<style>:root{color-scheme:light dark;font:17px system-ui}body{height:90vh;margin:0;display:grid;place-content:center;text-align:center}</style>\
<h1>Sem contato com o hub do laborat&oacute;rio</h1><p>Confira se o computador do hub est&aacute; ligado. Esta p&aacute;gina tenta de novo sozinha.</p>";

/// Answers on `listener` (this computer only) with what the hub says. Runs until the handle is dropped or aborted.
pub async fn visit(listener: TcpListener, key: SecretKey, home: &Home) -> Result<(watch::Receiver<State>, tokio::task::JoinHandle<()>)> {
    let (ep, _mdns) = endpoint(key, home.outside, None, vec![], None).await?;
    let (state, rx) = watch::channel(State::Looking);
    let door = Arc::new(Door { ep, hub: home.hub.parse()?, open: Default::default(), state });
    let task = tokio::spawn(async move {
        let serve = async {
            loop {
                let Ok((mut s, _)) = listener.accept().await else {
                    sleep(Duration::from_millis(200)).await;
                    continue;
                };
                let door = door.clone();
                tokio::spawn(async move {
                    #[cfg(feature = "serial")]
                    if serial::is_for_us(&s).await {
                        let _ = serial::answer(s).await;
                        return;
                    }
                    let mut streams = None;
                    // known to be away: says so soon, and the page goes on with its own copies
                    let known = *door.state.borrow() == State::Connected;
                    let c = timeout(Duration::from_millis(if known { 12_000 } else { 1500 }), door.connection()).await;
                    if let Ok(Some(c)) = c {
                        streams = c.open_bi().await.ok();
                    }
                    if let Some((send, recv)) = streams {
                        return join(s, send, recv, true).await;
                    }
                    let mut asked = [0u8; 4096];
                    let _ = timeout(Duration::from_secs(5), s.read(&mut asked)).await;
                    no_hub(&mut s).await;
                });
            }
        };
        tokio::join!(serve, door.watch());
    });
    Ok((rx, task))
}

async fn no_hub(s: &mut (impl AsyncWriteExt + Unpin)) {
    let _ = s.write_all(format!("HTTP/1.1 503 Service Unavailable\r\nX-Quanta-Hub: away\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nConnection: close\r\nContent-Length: {}\r\n\r\n{NO_HUB}", NO_HUB.len()).as_bytes()).await;
    let _ = s.shutdown().await;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn codes_and_links() {
        assert_eq!(tidy("abcd-ef gO"), "ABCDEFG0");
        assert_eq!(read_invite(" abcd-efgh ").1, "ABCDEFGH");
        let id = SecretKey::generate().public();
        assert_eq!(read_invite(&format!("quanta:{id}:ABCD-EFGH")), (Some(id), "ABCDEFGH".into(), true));
        assert_eq!(read_invite(&format!("quanta:{id}:ABCD-EFGH:rede")), (Some(id), "ABCDEFGH".into(), false));
    }

    #[test]
    fn same_proof_as_the_server() {
        // tests/test_hub.py makes the same numbers in Python
        let (a, b) = (SecretKey::from_bytes(&[1; 32]).public(), SecretKey::from_bytes(&[2; 32]).public());
        println!("{a} {b}");
        assert_eq!(proof("abcd-efgh", "device", &a, &b).unwrap(), include_str!("../proof.txt").trim());
    }
}
