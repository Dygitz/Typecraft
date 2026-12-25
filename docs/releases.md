# Desktop builds and release approval

Open [Tests on main](https://github.com/Dygitz/Typecraft/actions/workflows/tests.yml?query=branch%3Amain), choose a successful push, and download the artifact for your operating system. GitHub requires sign-in for Actions downloads. Artifacts expire after 14 days. Pull request artifacts are for testing only. A green build does not publish a public release.

| Artifact | Target | Install | Signing |
| --- | --- | --- | --- |
| macos-arm64 | Apple Silicon, macOS 26 runner | Extract the ZIP and open Typecraft.app | Ad hoc signature, no Developer ID or notarization |
| windows-x64 | Windows x86-64, MSVC | Extract the entire ZIP. Run typecraft.exe beside typecraft-worker.exe. Requires WebView2. | No Authenticode signature |
| linux-x64 | Ubuntu 24.04, x86-64 | Install the local .deb with apt | Unsigned Debian package |

The OS may warn about or block test builds. Use a trusted source build if you cannot verify the package. A checksum establishes file integrity only. It does not authenticate the publisher.

## What runs

Each runner builds its own engine from pinned upstream checkouts, compiles the locked Rust and npm dependencies, bundles the application and verifies a native launch, edit, project save, reset, reopen and matching TTF export. A separate frozen worker check exercises a locked glyph, WOFF2 and shutdown with no interpreter on its search path. The Linux check runs the installed package in a Python-free container with networking disabled. The Mac and Windows checks exercise the extracted applications with offline commands and no provider credentials. Those runners retain normal network access for build tools.

Each package carries worker and studio dependency notices and a build manifest. The adjacent JSON records the source revision, commit timestamp, engine pins, target, toolchain versions, Python distributions and dependency input digests. The source timestamp supplies SOURCE_DATE_EPOCH. Native toolchains and archive timestamps can vary, so rebuilds are not guaranteed byte-identical.

To reproduce from the source revision, follow the [CI workflow](../.github/workflows/tests.yml) on the matching runner OS. Check out the two engine revisions under vendor/punchcutter and vendor/fontcel. Use Python 3.12 in a fresh virtual environment, Node 24 and stable Rust. Install the three requirements files from CI, run the frontend build, then run `python desktop/package.py`. On Linux run the additional [container check](desktop.md#offline-check). The packaging script expects a Git checkout and reads revision information directly from each repository.

## Maintainer checklist

1. Match the version in desktop/Cargo.toml, desktop/tauri.conf.json and frontend/package.json. Regenerate both lockfiles for a version bump. Merge through a reviewed, passing PR.
2. Choose a successful push on protected main. Check that the unit job and all three package jobs passed on the same SHA. Download only that run's artifacts. Never promote builds from a PR or a fork.
3. Unpack the artifact wrappers into one directory. Run `sha256sum -c *.sha256` or `shasum -a 256 -c *.sha256`. Check the version, source SHA, target and engine pins in every JSON. Review notices, signing status and known limitations. Exercise native open, save and export dialogs on each platform.
4. A maintainer creates a draft against that exact commit with a new v-prefixed version tag. Attach the three packages, JSON manifests and checksum files. Describe supported targets and signing status. Review the draft and explicitly approve publication through GitHub Releases. Do not label unsigned previews as signed or notarized.
5. Release credentials belong only in an approved release environment. Tests use read-only repository permissions and no signing or release secrets. Signing or repackaging changes the bytes and requires fresh smoke tests, manifests and checksums before publication.
