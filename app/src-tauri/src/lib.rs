use std::{
    collections::HashMap,
    sync::{
        atomic::{AtomicU64, Ordering},
        Arc, Mutex,
    },
    time::Duration,
};

use serde_json::{json, Value};
use tauri::{AppHandle, Emitter, Manager, State};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, ShortcutState};
use tauri_plugin_shell::{process::CommandChild, process::CommandEvent, ShellExt};
use tokio::sync::oneshot;

// Each pending request remembers which core generation it was sent to, so an old
// child dying cannot fail requests belonging to the replacement child.
type Pending = Arc<Mutex<HashMap<u64, (u64, oneshot::Sender<Value>)>>>;

const RPC_TIMEOUT: Duration = Duration::from_secs(300);

#[derive(Default)]
struct Core {
    child: Mutex<Option<CommandChild>>,
    pending: Pending,
    next_id: AtomicU64,
    last_id: AtomicU64,
    generation: AtomicU64,
    running: Mutex<bool>,
    spawn_lock: Mutex<()>,
    media_keys: Mutex<bool>,
}

fn fail_generation(pending: &Pending, generation: u64, message: &str) {
    let mut guard = pending.lock().unwrap();
    let ids: Vec<u64> = guard
        .iter()
        .filter(|(_, (g, _))| *g == generation)
        .map(|(id, _)| *id)
        .collect();
    for id in ids {
        if let Some((_, tx)) = guard.remove(&id) {
            let _ = tx.send(json!({"id": id, "ok": false,
                "error": {"message": message, "code": "internal"}}));
        }
    }
}

fn spawn_core(app: &AppHandle, core: &Core) -> Result<(), String> {
    let shell = app.shell();
    let cmd = if cfg!(debug_assertions) {
        // Dev: run the Python package from the repo (app/ is inside it).
        let root = std::env::current_dir()
            .ok()
            .and_then(|p| {
                p.ancestors()
                    .find(|a| a.join("cadenza").is_dir())
                    .map(|a| a.to_path_buf())
            })
            .ok_or("cannot find cadenza package")?;
        let py = if cfg!(windows) { "python" } else { "python3" };
        shell
            .command(py)
            .args(["-m", "cadenza", "serve"])
            .env("PYTHONPATH", root.to_string_lossy().to_string())
            .env("PYTHONUNBUFFERED", "1")
    } else {
        shell
            .sidecar("cadenza-core")
            .map_err(|e| e.to_string())?
            .args(["serve"])
    };
    let (mut rx, child) = cmd.spawn().map_err(|e| e.to_string())?;
    *core.child.lock().unwrap() = Some(child);
    *core.running.lock().unwrap() = true;
    let generation = core.generation.fetch_add(1, Ordering::SeqCst) + 1;

    let pending = core.pending.clone();
    let handle = app.clone();
    tauri::async_runtime::spawn(async move {
        let mut buf = String::new();
        while let Some(ev) = rx.recv().await {
            match ev {
                CommandEvent::Stdout(bytes) => {
                    buf.push_str(&String::from_utf8_lossy(&bytes));
                    while let Some(nl) = buf.find('\n') {
                        let line: String = buf.drain(..=nl).collect();
                        let line = line.trim();
                        if line.is_empty() {
                            continue;
                        }
                        let Ok(msg) = serde_json::from_str::<Value>(line) else {
                            continue;
                        };
                        if msg.get("event").is_some() {
                            let _ = handle.emit("core-event", msg);
                        } else if let Some(id) = msg.get("id").and_then(Value::as_u64) {
                            let mut guard = pending.lock().unwrap();
                            if guard.get(&id).map(|(g, _)| *g == generation).unwrap_or(false) {
                                if let Some((_, tx)) = guard.remove(&id) {
                                    let _ = tx.send(msg);
                                }
                            }
                        }
                    }
                }
                CommandEvent::Stderr(bytes) => {
                    eprintln!("[core] {}", String::from_utf8_lossy(&bytes).trim_end());
                }
                CommandEvent::Terminated(t) => {
                    fail_generation(&pending, generation, &format!("core exited (code {:?})", t.code));
                    if let Some(c) = handle.try_state::<Arc<Core>>() {
                        if c.generation.load(Ordering::SeqCst) == generation {
                            *c.running.lock().unwrap() = false;
                            *c.child.lock().unwrap() = None;
                        }
                    }
                    let _ = handle.emit("core-event", json!({"event": "exit", "code": t.code}));
                    break;
                }
                CommandEvent::Error(e) => {
                    fail_generation(&pending, generation, &e);
                    if let Some(c) = handle.try_state::<Arc<Core>>() {
                        if c.generation.load(Ordering::SeqCst) == generation {
                            *c.running.lock().unwrap() = false;
                            *c.child.lock().unwrap() = None;
                        }
                    }
                }
                _ => {}
            }
        }
    });
    Ok(())
}

#[tauri::command]
fn next_request_id(core: State<'_, Arc<Core>>) -> u64 {
    core.next_id.fetch_add(1, Ordering::SeqCst) + 1
}

#[tauri::command]
fn core_running(core: State<'_, Arc<Core>>) -> bool {
    *core.running.lock().unwrap()
}

#[tauri::command]
async fn rpc(
    id: u64,
    method: String,
    params: Value,
    app: AppHandle,
    core: State<'_, Arc<Core>>,
) -> Result<Value, String> {
    // Ids come from next_request_id; reject duplicates and stale ids so a caller
    // cannot overwrite another request's pending sender.
    let previous = core.last_id.fetch_max(id, Ordering::SeqCst);
    if id <= previous || id == 0 {
        return Err("stale request id".into());
    }
    if !*core.running.lock().unwrap() {
        let _guard = core.spawn_lock.lock().unwrap();
        if !*core.running.lock().unwrap() {
            spawn_core(&app, &core)?; // restart after a crash, only once
        }
    }
    let generation = core.generation.load(Ordering::SeqCst);
    let (tx, rx) = oneshot::channel();
    core.pending.lock().unwrap().insert(id, (generation, tx));
    let line = json!({"id": id, "method": method, "params": params}).to_string() + "\n";
    {
        let mut guard = core.child.lock().unwrap();
        let child = guard.as_mut().ok_or("core not running")?;
        if let Err(e) = child.write(line.as_bytes()) {
            core.pending.lock().unwrap().remove(&id);
            return Err(e.to_string());
        }
    }
    match tokio::time::timeout(RPC_TIMEOUT, rx).await {
        Ok(Ok(reply)) => Ok(reply),
        Ok(Err(_)) => Err("core closed before replying".into()),
        Err(_) => {
            core.pending.lock().unwrap().remove(&id);
            Err("core did not reply in time".into())
        }
    }
}

#[tauri::command]
fn media_keys(enabled: bool, app: AppHandle, core: State<'_, Arc<Core>>) -> Result<(), String> {
    let mut active = core.media_keys.lock().unwrap();
    if *active == enabled {
        return Ok(());
    }
    let shortcuts = app.global_shortcut();
    if enabled {
        let bindings = [
            ("MediaPlayPause", "toggle"),
            ("MediaTrackNext", "next"),
            ("MediaTrackPrev", "previous"),
            ("MediaStop", "stop"),
        ];
        for (key, action) in bindings {
            let action = action.to_string();
            if let Err(error) = shortcuts.on_shortcut(key, move |app, _, event| {
                if event.state == ShortcutState::Pressed {
                    let _ = app.emit("cadenza-media-key", json!({"action": action}));
                }
            }) {
                let _ = shortcuts.unregister_all();
                return Err(error.to_string());
            }
        }
    } else if let Err(error) = shortcuts.unregister_all() {
        return Err(error.to_string());
    }
    *active = enabled;
    Ok(())
}

#[tauri::command]
fn window_effect(window: tauri::WebviewWindow) -> String {
    #[cfg(target_os = "windows")]
    {
        if window_vibrancy::apply_mica(&window, None).is_ok() {
            return "mica".into();
        }
        if window_vibrancy::apply_acrylic(&window, Some((18, 18, 24, 120))).is_ok() {
            return "acrylic".into();
        }
    }
    #[cfg(target_os = "macos")]
    {
        if window_vibrancy::apply_vibrancy(
            &window,
            window_vibrancy::NSVisualEffectMaterial::UnderWindowBackground,
            None,
            None,
        )
        .is_ok()
        {
            return "vibrancy".into();
        }
    }
    let _ = &window;
    "none".into()
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let core = Arc::new(Core::default());
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .manage(core.clone())
        .setup(move |app| {
            if let Err(e) = spawn_core(app.handle(), &core) {
                eprintln!("core failed to start: {e}");
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            rpc,
            next_request_id,
            core_running,
            media_keys,
            window_effect
        ])
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                if let Some(c) = window.app_handle().try_state::<Arc<Core>>() {
                    if let Some(child) = c.child.lock().unwrap().take() {
                        let _ = child.kill();
                    }
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running Cadenza");
}
