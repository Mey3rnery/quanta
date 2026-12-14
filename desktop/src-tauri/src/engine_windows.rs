//! The picture of a store's page on Windows. WebView2 takes it by the same protocol the browser's developer tools use, which also lays the page out wide
//! and reaches below what is on the screen. The Linux one is in engine.rs.
use std::time::Duration;

use serde_json::{json, Value};
use webview2_com::CallDevToolsProtocolMethodCompletedHandler;
use windows_core::HSTRING;

const WIDE: f64 = 1280.0;
/// The same as on Linux: how much of a long page is kept, in widths.
const TALL: f64 = 2.3;

async fn ask(window: &tauri::WebviewWindow, method: &'static str, with: Value) -> Option<Value> {
    let (tell, told) = tokio::sync::oneshot::channel();
    window
        .with_webview(move |v| {
            let (method, with) = (HSTRING::from(method), HSTRING::from(with.to_string()));
            let done = CallDevToolsProtocolMethodCompletedHandler::create(Box::new(move |how, said: String| {
                let _ = tell.send(how.ok().and_then(|_| serde_json::from_str(&said).ok()));
                Ok(())
            }));
            // not being able to ask drops `done`, and who waits learns it
            unsafe {
                if let Ok(core) = v.controller().CoreWebView2() {
                    let _ = core.CallDevToolsProtocolMethod(&method, &with, &done);
                }
            }
        })
        .ok()?;
    tokio::time::timeout(Duration::from_secs(15), told).await.ok()?.ok()?
}

/// A narrow window gets the store's page for phones, where the price is far below: the page is laid out wide, and the window stays as it is.
pub async fn widen(window: &tauri::WebviewWindow) {
    ask(window, "Emulation.setDeviceMetricsOverride", json!({"width": WIDE, "height": 900, "deviceScaleFactor": 1, "mobile": false})).await;
}

/// From the top of the page, as a PNG in base64. Longer pages are cut.
pub async fn picture(window: &tauri::WebviewWindow) -> Option<String> {
    let size = ask(window, "Page.getLayoutMetrics", json!({})).await;
    let long = size.and_then(|s| s["cssContentSize"]["height"].as_f64()).unwrap_or(900.0).clamp(1.0, WIDE * TALL);
    let shot = ask(window, "Page.captureScreenshot", json!({"format": "png", "captureBeyondViewport": true, "clip": {"x": 0, "y": 0, "width": WIDE, "height": long, "scale": 1}})).await;
    ask(window, "Emulation.clearDeviceMetricsOverride", json!({})).await;
    shot?["data"].as_str().map(String::from)
}
