"""Build and test one native package on its target OS. No publishing credentials."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "artifacts"
RELEASE = HERE / "target/release"
NOTICES = HERE / "notices"
TARGETS = {
    "x86_64-unknown-linux-gnu": ("linux-x64", ".deb", "unsigned"),
    "aarch64-apple-darwin": ("macos-arm64", ".zip", "ad hoc, not notarized"),
    "x86_64-pc-windows-msvc": ("windows-x64", ".zip", "unsigned"),
}


def output(*args):
    return subprocess.check_output(args, cwd=HERE, text=True, encoding="utf-8", timeout=150).strip()


def run(*args, **kwargs):
    subprocess.run(args, cwd=HERE, check=True, **kwargs)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def licenses(target):
    packages = json.loads(output("cargo", "metadata", "--offline", "--format-version", "1",
                                 "--locked", "--filter-platform", target))["packages"]
    entries = []
    for p in packages:
        if not p["source"]:
            continue
        entries.append((p["name"], p["version"], p["license"], p.get("repository"),
                        Path(p["manifest_path"]).parent))

    frontend = ROOT / "frontend"
    for name, p in json.loads((frontend / "package-lock.json").read_bytes())["packages"].items():
        if name and not p.get("dev"):
            entries.append((name.split("node_modules/")[-1], p["version"], p.get("license"),
                            "https://www.npmjs.com/package/" + name.split("node_modules/")[-1],
                            frontend / name))
    texts = []
    for name, version, license_id, link, directory in sorted(entries):
        texts.append(f"--- {name} {version} | {license_id or 'See upstream license'} | {link or ''} ---")
        for path in sorted(directory.iterdir()):
            if path.is_file() and path.name.lower().startswith(("license", "copying", "notice", "copyright")):
                texts.append(path.read_text(encoding="utf-8", errors="replace"))
    (NOTICES / "studio.txt").write_text("\n\n".join(texts), encoding="utf-8", newline="\n")


def metadata(target):
    version = tomllib.loads((HERE / "Cargo.toml").read_text())["package"]["version"]
    for path in [HERE / "tauri.conf.json", ROOT / "frontend/package.json"]:
        if json.loads(path.read_bytes())["version"] != version:
            raise RuntimeError(f"Version mismatch in {path.name}")
    inputs = ["desktop/Cargo.lock", "frontend/package-lock.json", "requirements-engine.txt",
              "requirements-provider.txt", "desktop/worker/requirements.txt"]
    return {
        "version": version, "target": target, "signing": TARGETS[target][2],
        "commit": output("git", "rev-parse", "HEAD"),
        "sourceDateEpoch": int(output("git", "log", "-1", "--format=%ct")),
        "engines": {name: output("git", "-C", str(ROOT / "vendor" / name), "rev-parse", "HEAD")
                    for name in ("punchcutter", "fontcel")},
        "inputSha256": {name: digest(ROOT / name) for name in inputs},
        "rust": output("rustc", "--version"), "python": sys.version.split()[0],
        "node": output("node", "--version"),
        "pythonPackages": output(sys.executable, "-m", "pip", "list", "--format=freeze",
                                 "--disable-pip-version-check").splitlines(),
    }


def test_app(exe, working):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("PYTHON", "VIRTUAL_ENV", "GITHUB_", "ACTIONS_"))}
    result = subprocess.run([exe, "--smoke-test"], cwd=working, env=env, timeout=240,
                            stdout=subprocess.DEVNULL if sys.platform == "win32" else subprocess.PIPE, check=True)
    # Windows GUI applications have no console. The smoke command exits
    # nonzero on failure. On macOS also require the explicit success marker.
    if sys.platform != "win32" and b"TYPECRAFT_SMOKE_OK" not in result.stdout:
        raise RuntimeError("The studio exited without finishing its checks")
    print("Packaged studio passed launch, save, reset, reopen and TTF export.")


def bundle(package):
    if sys.platform == "win32":
        with ZipFile(package, "w", ZIP_DEFLATED) as archive:
            for path in [RELEASE / "typecraft.exe", RELEASE / "typecraft-worker.exe"]:
                archive.write(path, "Typecraft/" + path.name)
            for path in NOTICES.glob("*.txt"):
                archive.write(path, "Typecraft/notices/" + path.name)
        with tempfile.TemporaryDirectory() as temp:
            with ZipFile(package) as archive:
                archive.extractall(temp)
            test_app(Path(temp) / "Typecraft/typecraft.exe", temp)
    else:
        mac = sys.platform == "darwin"
        run("npx", "--yes", "@tauri-apps/cli@2.13.1", "bundle", "--bundles", "app" if mac else "deb")
        if mac:
            app = RELEASE / "bundle/macos/Typecraft.app"
            run("codesign", "--force", "--deep", "--sign", "-", app)
            run("codesign", "--verify", "--deep", "--strict", app)
            run("ditto", "-c", "-k", "--keepParent", app, package)
            with tempfile.TemporaryDirectory() as temp:
                run("ditto", "-x", "-k", package, temp)
                test_app(Path(temp) / app.name / "Contents/MacOS/typecraft", temp)
        else:
            deb, = (RELEASE / "bundle/deb").glob("*.deb")
            shutil.copyfile(deb, package)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step", choices=("freeze", "worker", "compile", "bundle", "all"), default="all")
    step = parser.parse_args().step
    target = next(s.split()[1] for s in output("rustc", "-vV").splitlines() if s.startswith("host:"))
    label, suffix, _ = TARGETS[target]
    info = metadata(target)
    os.environ["SOURCE_DATE_EPOCH"] = str(info["sourceDateEpoch"])
    stem = f"Typecraft-{info['version']}-{label}"
    OUT.mkdir(exist_ok=True)
    worker = HERE / "binaries" / ("typecraft-worker-" + target + (".exe" if sys.platform == "win32" else ""))
    if step in ("freeze", "all"):
        run(sys.executable, "worker/build.py", "--output", worker)
    if step in ("worker", "all"):
        run(sys.executable, "-u", "worker/smoke.py", worker)
    if step in ("freeze", "worker"):
        return
    build_info = NOTICES / "build.txt"
    if step in ("compile", "all"):
        run("cargo", "fetch", "--target", target, "--locked")
        licenses(target)
        build_info.write_text(json.dumps(info, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
        run("cargo", "build", "--release", "--locked")
    if step == "compile":
        return
    assets = [OUT / (stem + suffix), OUT / (stem + ".json")]
    bundle(assets[0])
    shutil.copyfile(build_info, assets[1])
    (OUT / (stem + ".sha256")).write_text(
        "".join(f"{digest(path)}  {path.name}\n" for path in assets), encoding="ascii", newline="\n"
    )


if __name__ == "__main__":
    main()
