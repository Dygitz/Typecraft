use std::{
    io::{BufRead, BufReader, Read, Write},
    process::{Child, Command, Stdio},
    sync::Mutex,
    thread,
    time::Duration,
};
use tauri::ipc::Channel;

const LIMIT: usize = 8 * 1024 * 1024;
pub type Session = Mutex<Option<Worker>>;

pub struct Worker(Child);

impl Worker {
    fn start(events: Channel<String>) -> std::io::Result<Self> {
        let path = std::env::current_exe()?
            .with_file_name(format!("typecraft-worker{}", std::env::consts::EXE_SUFFIX));
        let mut cmd = Command::new(path);
        #[cfg(unix)]
        {
            use std::os::unix::process::CommandExt;
            cmd.process_group(0);
        }
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000);
        }
        let mut child = cmd
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .env("PUNCHCUTTER_TELEMETRY", "0")
            .spawn()?;
        let mut reader = BufReader::new(child.stdout.take().unwrap());
        thread::spawn(move || {
            loop {
                let mut line = String::new();
                if reader
                    .by_ref()
                    .take(LIMIT as u64 + 1)
                    .read_line(&mut line)
                    .is_err()
                    || !line.ends_with('\n')
                    || line.len() > LIMIT
                {
                    break;
                }
                if events.send(line).is_err() {
                    return;
                }
            }
            // Empty frames are reserved for transport shutdown.
            let _ = events.send(String::new());
        });
        Ok(Self(child))
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        // EOF allows the worker and one-file loader to clean up normally.
        drop(self.0.stdin.take());
        for _ in 0..30 {
            if matches!(self.0.try_wait(), Ok(Some(_))) {
                return;
            }
            thread::sleep(Duration::from_millis(50));
        }
        #[cfg(unix)]
        {
            // SAFETY: the child has its own process group and has not been reaped.
            unsafe {
                libc::kill(-(self.0.id() as i32), libc::SIGKILL);
            }
        }
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

#[tauri::command]
pub async fn start_worker(
    events: Channel<String>,
    session: tauri::State<'_, Session>,
) -> Result<bool, String> {
    let mut slot = session.lock().map_err(|_| "Worker unavailable")?;
    drop(slot.take());
    *slot = Some(Worker::start(events).map_err(|_| "Could not start the bundled worker")?);
    Ok(super::smoke_mode())
}

#[tauri::command]
pub async fn send_frame(frame: String, session: tauri::State<'_, Session>) -> Result<(), String> {
    if frame.len() >= LIMIT || frame.contains(['\r', '\n']) {
        return Err("Invalid worker frame".into());
    }
    let mut slot = session.lock().map_err(|_| "Worker unavailable")?;
    let pipe = slot
        .as_mut()
        .and_then(|worker| worker.0.stdin.as_mut())
        .ok_or("Worker stopped")?;
    writeln!(pipe, "{frame}").map_err(|_| "Worker disconnected".into())
}
