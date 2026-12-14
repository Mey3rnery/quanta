//! The serial ports of this computer, for a page of Quanta that reads a balance plugged here. The page says what to send and gets
//! back what came: how balances speak is known by the server (instruments/dialects.py), in one place only.
//! `POST /app/serial`, answered by the door itself (visit), never by the hub. Only a page of that same door may ask: the address
//! is checked, and the header a form can't send.
use std::io::{Read, Write};
use std::time::{Duration, Instant};

use anyhow::{anyhow, bail, Context, Result};
use serde_json::{json, Value};
use serialport::{DataBits, FlowControl, Parity, SerialPortType, StopBits};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;

const ASK: &[u8] = b"POST /app/serial ";

/// Looks at what is being asked without taking it.
pub async fn is_for_us(s: &TcpStream) -> bool {
    let mut b = [0u8; ASK.len()];
    for _ in 0..50 {
        match s.peek(&mut b).await {
            Ok(n) if n == b.len() || !ASK.starts_with(&b[..n]) || n == 0 => return b == *ASK,
            Ok(_) => tokio::time::sleep(Duration::from_millis(10)).await,
            Err(_) => return false,
        }
    }
    false
}

pub async fn answer(mut s: TcpStream) -> Result<()> {
    let port = s.local_addr()?.port();
    let mut got = Vec::new();
    let mut part = [0u8; 8192];
    let (head, mut body) = loop {
        let n = tokio::time::timeout(Duration::from_secs(5), s.read(&mut part)).await??;
        got.extend_from_slice(&part[..n]);
        if let Some(i) = got.windows(4).position(|w| w == b"\r\n\r\n") {
            break (String::from_utf8_lossy(&got[..i]).to_lowercase(), got[i + 4..].to_vec());
        }
        if n == 0 || got.len() > 32_000 {
            bail!("pedido incompleto");
        }
    };
    let field = |name: &str| head.lines().find_map(|l| l.strip_prefix(name)).map(str::trim).unwrap_or("");
    let ours = field("origin:") == format!("http://localhost:{port}") && field("x-quanta:") == "1";
    let size: usize = field("content-length:").parse().unwrap_or(0);
    while ours && body.len() < size.min(100_000) {
        let n = tokio::time::timeout(Duration::from_secs(5), s.read(&mut part)).await??;
        if n == 0 {
            break;
        }
        body.extend_from_slice(&part[..n]);
    }
    let (code, out) = if !ours {
        ("403 Forbidden", json!({"detail": "não permitido"}))
    } else {
        match tokio::task::spawn_blocking(move || run(&serde_json::from_slice(&body)?)).await? {
            Ok(v) => ("200 OK", v),
            Err(e) => ("409 Conflict", json!({"detail": e.to_string()})),
        }
    };
    let out = out.to_string();
    s.write_all(format!("HTTP/1.1 {code}\r\nContent-Type: application/json\r\nCache-Control: no-store\r\nConnection: close\r\nContent-Length: {}\r\n\r\n{out}", out.len()).as_bytes()).await?;
    s.shutdown().await?;
    Ok(())
}

fn run(v: &Value) -> Result<Value> {
    match v["do"].as_str() {
        Some("ports") => Ok(json!(serialport::available_ports()?.into_iter().filter_map(|p| match p.port_type {
            SerialPortType::UsbPort(u) => {
                let label = [u.manufacturer, u.product].into_iter().flatten().collect::<Vec<_>>().join(" ");
                Some(json!({"port": p.port_name, "label": label}))
            }
            // Windows doesn't always say what a port is; on Linux the unknown ones are sockets nobody soldered
            _ if cfg!(windows) => Some(json!({"port": p.port_name, "label": ""})),
            _ => None,
        }).collect::<Vec<_>>())),
        Some("ask") => ask(v),
        _ => bail!("?"),
    }
}

fn ask(v: &Value) -> Result<Value> {
    let c = &v["conn"];
    let name = c["port"].as_str().filter(|p| !p.is_empty()).context("escolha a porta")?;
    let ms = |k: &str, most: u64| Duration::from_millis(v[k].as_u64().unwrap_or(0).min(most));
    let bytes = |k: &str| -> Vec<u8> { v[k].as_array().into_iter().flatten().filter_map(|b| b.as_u64().map(|b| b as u8)).collect() };
    let mut port = serialport::new(name, c["baud"].as_u64().unwrap_or(9600) as u32)
        .data_bits(if c["bits"] == 7 { DataBits::Seven } else { DataBits::Eight })
        .parity(match c["parity"].as_str() {
            Some("E") => Parity::Even,
            Some("O") => Parity::Odd,
            Some("N") | None => Parity::None,
            _ => bail!("esta paridade só funciona com a balança ligada ao computador do hub"),
        })
        .stop_bits(if c["stop"] == 2 { StopBits::Two } else { StopBits::One })
        .flow_control(match c["flow"].as_str() {
            Some("hw") => FlowControl::Hardware,
            Some("sw") => FlowControl::Software,
            _ => FlowControl::None,
        })
        .timeout(Duration::from_millis(50))
        .open()
        .map_err(|e| match e.kind() {
            serialport::ErrorKind::NoDevice => anyhow!("a porta {name} não existe agora ou está em uso: o cabo está ligado? Outro programa está usando?"),
            serialport::ErrorKind::Io(std::io::ErrorKind::PermissionDenied) => anyhow!("sem permissão para usar a porta. No Linux, entre no grupo da porta serial (uucp ou dialout) e reinicie o computador"),
            _ => anyhow!("não consegui abrir a porta {name}: {e}"),
        })?;
    let (wait, silence) = (ms("wait", 90_000), ms("silence", 5_000));
    let _ = port.clear(serialport::ClearBuffer::Input);
    port.write_all(&bytes("send")).map_err(|_| anyhow!("a balança não aceitou o pedido: confira o cabo"))?;
    let (mut got, start, mut last) = (Vec::new(), Instant::now(), Instant::now());
    let mut part = [0u8; 1024];
    while start.elapsed() < wait {
        match port.read(&mut part) {
            Ok(n) if n > 0 => {
                got.extend_from_slice(&part[..n]);
                last = Instant::now();
            }
            Ok(_) => {}
            Err(e) if e.kind() == std::io::ErrorKind::TimedOut => {}
            Err(_) => bail!("a conversa com a balança caiu: confira o cabo"),
        }
        if matches!(got.iter().rev().find(|b| **b != b' '), Some(b'\r' | b'\n' | 3)) && last.elapsed() >= silence {
            break;
        }
    }
    Ok(json!({"raw": got}))
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;
    use serialport::{SerialPort, TTYPort};
    use tokio::net::TcpListener;

    async fn post(origin: &str, body: &str) -> String {
        let l = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let at = l.local_addr().unwrap();
        let server = tokio::spawn(async move {
            let (s, _) = l.accept().await.unwrap();
            assert!(is_for_us(&s).await);
            answer(s).await.unwrap();
        });
        let mut s = TcpStream::connect(at).await.unwrap();
        let origin = origin.replace("PORT", &at.port().to_string());
        s.write_all(format!("POST /app/serial HTTP/1.1\r\nOrigin: {origin}\r\nX-Quanta: 1\r\nContent-Length: {}\r\n\r\n{body}", body.len()).as_bytes()).await.unwrap();
        let mut out = String::new();
        s.read_to_string(&mut out).await.unwrap();
        server.await.unwrap();
        out
    }

    #[tokio::test]
    async fn a_balance_on_a_cable() {
        let (mut balance, port) = TTYPort::pair().unwrap();
        let name = port.name().unwrap();
        drop(port); // only one at a time
        let body = json!({"do": "ask", "conn": {"port": name, "baud": 9600}, "send": [83, 13, 10], "wait": 3000}).to_string();
        assert!(post("http://evil.example", &body).await.starts_with("HTTP/1.1 403"));
        std::thread::spawn(move || {
            balance.set_timeout(Duration::from_secs(3)).unwrap();
            let mut b = [0u8; 3];
            while balance.read_exact(&mut b).is_err() {
                std::thread::sleep(Duration::from_millis(5)); // nobody on the other side yet
            }
            assert_eq!(&b, b"S\r\n");
            balance.write_all(b"S S  1.5 g\r\n").unwrap();
            std::thread::sleep(Duration::from_secs(1));
        });
        let out = post("http://localhost:PORT", &body).await;
        assert!(out.starts_with("HTTP/1.1 200"), "{out}");
        assert!(out.contains(&json!(b"S S  1.5 g\r\n".to_vec()).to_string()), "{out}");
    }
}
