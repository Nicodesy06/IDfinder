//! Desktop shell: starts the bundled Python backend (PyInstaller onedir) on a free loopback port with a
//! per-session random token, waits for /health, then opens the shared web UI. The remote-origin window
//! gets no Tauri IPC capabilities. The backend is stopped when the app exits.

use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

struct Backend(Mutex<Option<Child>>);

fn free_port() -> u16 {
    TcpListener::bind("127.0.0.1:0").and_then(|l| l.local_addr()).map(|a| a.port()).unwrap_or(8765)
}

fn token() -> String {
    let mut b = [0u8; 24];
    getrandom::fill(&mut b).expect("os randomness");
    b.iter().map(|x| format!("{x:02x}")).collect()
}

fn healthy(port: u16) -> bool {
    let Ok(mut s) = TcpStream::connect_timeout(&([127, 0, 0, 1], port).into(), Duration::from_millis(300)) else {
        return false;
    };
    let _ = s.set_read_timeout(Some(Duration::from_millis(800)));
    if s.write_all(b"GET /health HTTP/1.0\r\nHost: 127.0.0.1\r\n\r\n").is_err() {
        return false;
    }
    let mut buf = String::new();
    let _ = s.read_to_string(&mut buf);
    buf.starts_with("HTTP/1.1 200") || buf.starts_with("HTTP/1.0 200")
}

fn backend_exe(app: &tauri::App) -> Option<PathBuf> {
    let name = if cfg!(windows) { "djih-backend.exe" } else { "djih-backend" };
    if let Ok(p) = std::env::var("DJIH_BACKEND_EXE") {
        return Some(PathBuf::from(p));
    }
    let res = app.path().resource_dir().ok()?;
    let p = res.join("djih-backend").join(name);
    p.exists().then_some(p)
}

pub fn run() {
    tauri::Builder::default()
        .setup(|app| {
            let port = free_port();
            let tok = token();
            let url = if let Ok(dev) = std::env::var("DJIH_DEV_BACKEND_URL") {
                dev
            } else {
                let exe = backend_exe(app).ok_or("bundled backend not found")?;
                let mut cmd = Command::new(&exe);
                cmd.args(["serve", "--port", &port.to_string()])
                    .env("DJIH_HOST", "127.0.0.1")
                    .env("DJIH_PORT", port.to_string())
                    .env("DJIH_AUTH_TOKEN", &tok)
                    .env("DJIH_PARENT_PID", std::process::id().to_string())
                    .stdin(Stdio::null());
                #[cfg(windows)]
                {
                    use std::os::windows::process::CommandExt;
                    cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
                }
                let child = cmd.spawn().map_err(|e| format!("cannot start backend {exe:?}: {e}"))?;
                app.manage(Backend(Mutex::new(Some(child))));
                format!("http://127.0.0.1:{port}/?token={tok}")
            };
            let win = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("DJ ID Hunter")
                .inner_size(1360.0, 860.0)
                .min_inner_size(900.0, 600.0)
                .build()?;
            std::thread::spawn(move || {
                let start = Instant::now();
                let target: tauri::Url = url.parse().expect("valid url");
                let check_port = target.port().unwrap_or(port);
                while start.elapsed() < Duration::from_secs(90) {
                    if healthy(check_port) {
                        let _ = win.navigate(target);
                        return;
                    }
                    std::thread::sleep(Duration::from_millis(250));
                }
                let _ = win.eval("document.getElementById('m').textContent='The local engine did not start. See logs in the app data folder.'");
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                if let Some(state) = app.try_state::<Backend>() {
                    if let Some(mut c) = state.0.lock().unwrap().take() {
                        let _ = c.kill();
                        let _ = c.wait();
                    }
                }
            }
        });
}
