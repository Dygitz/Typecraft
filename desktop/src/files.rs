use base64::{engine::general_purpose::STANDARD, Engine};
use std::{
    fs::File,
    io::{Read, Write},
    path::Path,
};
use tauri_plugin_dialog::DialogExt;
use tempfile::NamedTempFile;

const PROJECT_LIMIT: usize = 2 * 1024 * 1024;

#[tauri::command]
pub async fn open_project(app: tauri::AppHandle) -> Result<Option<String>, String> {
    let Some(file) = app
        .dialog()
        .file()
        .add_filter("Typecraft", &["typecraft"])
        .blocking_pick_file()
    else {
        return Ok(None);
    };
    let path = file.into_path().map_err(|_| "Choose a local project")?;
    check_extension(&path, "typecraft")?;
    let mut bytes = Vec::new();
    File::open(path)
        .and_then(|file| file.take(PROJECT_LIMIT as u64 + 1).read_to_end(&mut bytes))
        .map_err(|_| "Cannot read project")?;
    if bytes.len() > PROJECT_LIMIT {
        return Err("Project exceeds 2 MiB".into());
    }
    Ok(Some(STANDARD.encode(bytes)))
}

fn check_extension(path: &Path, ext: &str) -> Result<(), String> {
    if path.extension().and_then(|v| v.to_str()) != Some(ext) {
        return Err(format!("Choose a .{ext} file"));
    }
    Ok(())
}

fn validate(name: &str, content: &[u8]) -> Result<&'static str, String> {
    let (family, suffix) = name.rsplit_once('.').ok_or("Missing extension")?;
    // The variable suffix is outside the 48-character family name budget.
    let family = match suffix {
        "ttf" | "woff2" => family.strip_suffix("-Variable").unwrap_or(family),
        _ => family,
    };
    if family.is_empty()
        || family.len() > 48
        || !family
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b' ' | b'-'))
    {
        return Err("Invalid file name".into());
    }
    match suffix {
        "typecraft" if content.len() <= PROJECT_LIMIT && content.starts_with(b"PK\x03\x04") => {
            Ok("typecraft")
        }
        "ttf" if content.starts_with(b"\0\x01\0\0") => Ok("ttf"),
        "otf" if content.starts_with(b"OTTO") => Ok("otf"),
        "woff2" if content.starts_with(b"wOF2") => Ok("woff2"),
        _ => Err("Invalid export".into()),
    }
}

#[tauri::command]
pub async fn save_file(app: tauri::AppHandle, name: String, data: String) -> Result<bool, String> {
    if data.len() > 8 * 1024 * 1024 {
        return Err("Export too large".into());
    }
    let bytes = STANDARD.decode(data).map_err(|_| "Invalid file data")?;
    let ext = validate(&name, &bytes)?;
    let Some(file) = app
        .dialog()
        .file()
        .add_filter(ext, &[ext])
        .set_file_name(name)
        .blocking_save_file()
    else {
        return Ok(false);
    };
    let path = file.into_path().map_err(|_| "Choose a local file")?;
    check_extension(&path, ext)?;
    persist(&path, &bytes)
        .map_err(|_| "Could not save. Verify the destination is writable.".to_string())?;
    Ok(true)
}

fn persist(path: &Path, bytes: &[u8]) -> std::io::Result<()> {
    let mut temp = NamedTempFile::new_in(path.parent().ok_or(std::io::ErrorKind::InvalidInput)?)?;
    temp.write_all(bytes)?;
    temp.as_file().sync_all()?;
    temp.persist(path)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn export_otf_and_variable_names_with_valid_signatures() {
        assert_eq!(validate("Orbit.otf", b"OTTO"), Ok("otf"));
        assert!(validate("Orbit.otf", b"wOF2").is_err());
        let base = "A".repeat(48);
        assert!(validate(&format!("{base}-Variable.ttf"), b"\0\x01\0\0").is_ok());
        assert!(validate(&format!("{base}-Variable.woff2"), b"wOF2").is_ok());
        assert!(validate(&format!("{base}x-Variable.woff2"), b"wOF2").is_err());
        assert!(validate(&format!("{base}-Variable.otf"), b"OTTO").is_err());
    }

    #[test]
    fn restrict_names_and_atomically_replace_the_selected_file() {
        assert!(validate("../Orbit.ttf", b"\0\x01\0\0").is_err());
        assert!(validate("Orbit.exe", b"wOF2").is_err());
        assert!(validate("Orbit.woff2", b"PK\x03\x04").is_err());
        assert!(validate("Orbit.typecraft", b"PK\x03\x04").is_ok());
        assert!(check_extension(Path::new("Orbit.txt"), "ttf").is_err());
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().join("Orbit.ttf");
        persist(&file, b"old").unwrap();
        persist(&file, b"updated").unwrap();
        assert_eq!(std::fs::read(&file).unwrap(), b"updated");
    }
}
