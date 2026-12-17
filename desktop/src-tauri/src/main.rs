//! Memory Engine desktop shell: one window and a tray around the local backend.
//!
//! The backend stays the systemd service on 127.0.0.1. This shell only shows its pages:
//! the window may navigate to 127.0.0.1:<port> and to the bundled "not running" page,
//! nowhere else. No window gets Tauri IPC (there are no capabilities), so the pages can't
//! call into Rust. Tray actions talk to the page with plain DOM events instead.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::webview::Url;
use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};

const MAIN: &str = "main";
const CAPTURE: &str = "capture";

fn port() -> u16 {
    std::env::var("MEMORY_ENGINE_PORT")
        .ok()
        .and_then(|p| p.parse().ok())
        .unwrap_or(8765)
}

fn backend(path: &str) -> Url {
    Url::parse(&format!("http://127.0.0.1:{}{}", port(), path)).expect("valid local URL")
}

/// Only our own backend and the bundled fallback page. Web links open in the browser.
fn allow(url: &Url) -> bool {
    let local = url.host_str() == Some("127.0.0.1") && url.port_or_known_default() == Some(port());
    let bundled = url.scheme() == "tauri" || url.host_str() == Some("tauri.localhost");
    if !(local || bundled) && url.scheme() == "https" {
        let _ = std::process::Command::new("xdg-open")
            .arg(url.as_str())
            .spawn();
    }
    local || bundled
}

fn show(app: &AppHandle) -> Option<WebviewWindow> {
    let w = app.get_webview_window(MAIN)?;
    let _ = w.unminimize();
    let _ = w.show();
    let _ = w.set_focus();
    Some(w)
}

fn open_capture(app: &AppHandle) {
    if let Some(w) = app.get_webview_window(CAPTURE) {
        let _ = w.show();
        let _ = w.set_focus();
        return;
    }
    let _ = WebviewWindowBuilder::new(app, CAPTURE, WebviewUrl::External(backend("/capture")))
        .title("Quick capture")
        .inner_size(480.0, 300.0)
        .resizable(false)
        .always_on_top(true)
        .center()
        .on_navigation(allow)
        .build();
}

fn tray(app: &AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "Open Memory Engine", true, None::<&str>)?;
    let capture = MenuItem::with_id(app, "capture", "Quick capture", true, None::<&str>)?;
    let guard = MenuItem::with_id(app, "guard", "Guard status", true, None::<&str>)?;
    let lock = MenuItem::with_id(app, "lock", "Lock now", true, None::<&str>)?;
    let on_login = app.autolaunch().is_enabled().unwrap_or(false);
    let login =
        CheckMenuItem::with_id(app, "login", "Start on login", true, on_login, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
    let sep = || PredefinedMenuItem::separator(app);
    let menu = Menu::with_items(
        app,
        &[
            &open,
            &capture,
            &guard,
            &sep()?,
            &lock,
            &login,
            &sep()?,
            &quit,
        ],
    )?;

    let mut builder = TrayIconBuilder::with_id("tray")
        .tooltip("Memory Engine")
        .menu(&menu);
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }
    builder
        .on_menu_event(move |app, event| match event.id().as_ref() {
            "open" => {
                show(app);
            }
            "capture" => open_capture(app),
            "guard" => {
                if let Some(w) = show(app) {
                    let _ = w.eval("location.hash = '#/settings/privacy'");
                }
            }
            // The page locks itself (it holds the session and CSRF token, the shell doesn't).
            "lock" => {
                if let Some(w) = app.get_webview_window(MAIN) {
                    let _ = w.eval("window.dispatchEvent(new Event('me:lock'))");
                }
            }
            "login" => {
                let auto = app.autolaunch();
                let now = auto.is_enabled().unwrap_or(false);
                let _ = if now { auto.disable() } else { auto.enable() };
                let _ = login.set_checked(auto.is_enabled().unwrap_or(!now));
            }
            "quit" => app.exit(0),
            _ => {}
        })
        .build(app)?;
    Ok(())
}

fn main() {
    let hidden = std::env::args().any(|a| a == "--hidden");
    tauri::Builder::default()
        // First, so a second launch just brings the running window forward.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            show(app);
        }))
        .plugin(tauri_plugin_autostart::init(
            MacosLauncher::LaunchAgent,
            Some(vec!["--hidden"]),
        ))
        .setup(move |app| {
            let start = format!("index.html?port={}", port());
            let main = WebviewWindowBuilder::new(app, MAIN, WebviewUrl::App(start.into()))
                .title("Memory Engine")
                .inner_size(1200.0, 820.0)
                .min_inner_size(360.0, 520.0)
                .visible(!hidden)
                .on_navigation(allow)
                .build()?;
            // Closing the window keeps the app in the tray; Quit is in the tray menu.
            let w = main.clone();
            main.on_window_event(move |e| {
                if let WindowEvent::CloseRequested { api, .. } = e {
                    api.prevent_close();
                    let _ = w.hide();
                }
            });
            tray(app.handle())?;
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("failed to start Memory Engine desktop");
}
