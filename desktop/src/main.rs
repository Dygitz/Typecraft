#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod files;
mod worker;

use std::sync::atomic::{AtomicBool, Ordering};
use tauri::{Manager, RunEvent, WindowEvent};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons};

fn smoke_mode() -> bool {
    std::env::args_os()
        .nth(1)
        .is_some_and(|arg| arg == "--smoke-test")
}

#[tauri::command]
fn finish_smoke(app: tauri::AppHandle, success: bool) {
    if smoke_mode() {
        if success {
            println!("TYPECRAFT_SMOKE_OK");
        }
        app.exit(if success { 0 } else { 1 });
    }
}

#[tauri::command]
fn mark_dirty(dirty: bool, unsaved: tauri::State<'_, AtomicBool>) {
    unsaved.store(dirty, Ordering::Relaxed);
}

fn main() {
    tauri::Builder::default()
        .manage(worker::Session::default())
        .manage(AtomicBool::new(false))
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![
            worker::start_worker,
            worker::send_frame,
            files::open_project,
            files::save_file,
            finish_smoke,
            mark_dirty
        ])
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                if window.state::<AtomicBool>().load(Ordering::Relaxed) {
                    api.prevent_close();
                    let target = window.clone();
                    window
                        .dialog()
                        .message("Close Typecraft and discard unsaved edits?")
                        .buttons(MessageDialogButtons::OkCancel)
                        .show(move |ok| {
                            if ok {
                                let _ = target.destroy();
                            }
                        });
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("Failed to start Typecraft")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                if let Ok(mut slot) = app.state::<worker::Session>().lock() {
                    drop(slot.take());
                }
            }
        });
}
