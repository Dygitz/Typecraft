use base64::{engine::general_purpose::STANDARD, Engine};
fn main() {
    println!("cargo:rerun-if-changed=icons/icon.png.b64");
    let encoded = include_str!("icons/icon.png.b64")
        .lines()
        .collect::<String>();
    std::fs::write("icons/icon.png", STANDARD.decode(encoded).unwrap()).unwrap();
    tauri_build::build()
}
