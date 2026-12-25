use base64::{engine::general_purpose::STANDARD, Engine};

fn main() {
    println!("cargo:rerun-if-changed=icons/icon.png.b64");
    let encoded = include_str!("icons/icon.png.b64")
        .lines()
        .collect::<String>();
    let png = STANDARD.decode(encoded).unwrap();
    std::fs::write("icons/icon.png", &png).unwrap();
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows") {
        // Single PNG-backed ICO entry. The embedded icon is 128 x 128 RGBA.
        let mut ico = vec![0, 0, 1, 0, 1, 0, 128, 128, 0, 0, 1, 0, 32, 0];
        ico.extend_from_slice(&(png.len() as u32).to_le_bytes());
        ico.extend_from_slice(&22u32.to_le_bytes());
        ico.extend_from_slice(&png);
        std::fs::write("icons/icon.ico", ico).unwrap();
    }
    tauri_build::build()
}
