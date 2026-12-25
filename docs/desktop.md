# Typecraft desktop

See [desktop builds and release approval](releases.md) for Linux, Windows and macOS. These local instructions target Linux x86-64 on Ubuntu 24.04. The Debian package includes the React studio, a Tauri 2 host, a frozen Python worker and native font libraries. The installed editor requires a graphical session and works offline without a Python installation, Node.js, a local server or a model provider.

## Build from source

On Ubuntu 24.04 install Git, Python 3.12 with venv support, Node.js 24 and a current stable Rust toolchain. Start from the Typecraft root and install the native build dependencies.

```sh
sudo apt-get update
sudo apt-get install build-essential pkg-config libwebkit2gtk-4.1-dev libxdo-dev librsvg2-dev
npm --prefix frontend ci
npm --prefix frontend run build
```

Follow the [worker build](../desktop/worker/README.md) in the same terminal. This checks out the pinned engines, freezes the worker and creates its notices. Then run

```sh
cd desktop
cargo test --locked
cargo build --locked --release
npx --yes @tauri-apps/cli@2.13.1 bundle --bundles deb
sudo apt install ./target/release/bundle/deb/*.deb
typecraft
```

After editing the frontend, rebuild its assets before building Rust. After changing the engine, rebuild the worker and its notices. For the complete release metadata and notices, use the [release build](releases.md) and its pinned vendor checkouts.

## Files and privacy

**Open** selects a local .typecraft archive. **Save project** and **Export** use native save dialogs. Keep the proposed extension. Canceling a dialog leaves the project unchanged. The Rust host reads at most 2 MiB per archive and writes to a temporary file next to the destination before replacing it. The WebView receives file contents and can propose a family name. Only the user can choose a path. The window has no general filesystem or shell permissions.

The host starts its sibling typecraft-worker executable and exchanges newline-delimited frames over pipes. Reloading starts a fresh worker. On exit the host closes stdin and terminates the process group if graceful shutdown times out. Save before reloading. The studio uses the same [opt-in provider dialog](providers.md) as development mode. Cloud access on Linux requires an unlocked Secret Service keychain.

## Offline check

Run `typecraft --smoke-test` in a graphical session. The app loads the initial font, submits a width edit, saves, resets, reopens the project, verifies the loaded FontFace and compares the TTF export against the preview before exiting. It also opens an original lettering archive, loads its TTF and compares the exported proof byte for byte. Success prints `TYPECRAFT_SMOKE_OK`. The test uses only in-memory documents.

CI installs the Debian package in a new Ubuntu image, checks that Python is absent, then runs the installed WebView with networking disabled. A separate worker test checks editable archives, locked letters, both exports, restart and cleanup. To repeat the installation check from the repository root with Docker and a release build, run

```sh
context="$(mktemp -d)"
cp desktop/target/release/bundle/deb/*.deb "$context/"
docker build -f desktop/Smoke.Dockerfile -t typecraft-smoke "$context"
docker run --rm --network none typecraft-smoke
```
