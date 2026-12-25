# Bundled font worker

Build on the target architecture and OS. The Linux build uses a single PyInstaller executable for the Tauri sidecar. It carries CPython, the imported Punchcutter and Fontcel modules, the native font dependencies, OS keyring adapters and OpenType Sanitizer. No editor server or sample font assets are required.

From the repo root, follow the [compiler setup](../../docs/compiler.md#developer-setup) in a fresh Python 3.12 environment. Keep both pinned checkouts on `PYTHONPATH`. With the Rust toolchain installed, run the following in that terminal.

```sh
python -m pip install -r requirements-provider.txt -r desktop/worker/requirements.txt
target="$(rustc -vV | sed -n 's/^host: //p')"
worker="desktop/binaries/typecraft-worker-$target"
python desktop/worker/build.py --output "$worker"
python desktop/worker/smoke.py "$worker"
```

The smoke test drives the worker over pipes from an empty directory with an empty search path. It generates a TTF, locks a modified R, saves and reopens a project, exports WOFF2 and requests clean shutdown. On Linux it also checks that the Python process exits when its loader is forcibly terminated. Only the test driver uses the build interpreter. The Linux loader requires glibc, zlib and an executable temporary directory. Use a Linux build host no newer than the intended target distribution.

The desktop bundle includes `desktop/notices/worker.txt`, generated from Typecraft, upstream engines, Python, wheels and build tools. Keep these notices with the packaged app. Review native system libraries and their redistribution requirements before publishing a release.
