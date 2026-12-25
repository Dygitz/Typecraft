"""Exercise the packaged worker with no source paths or external executables."""

import argparse
import base64
import json
import os
import select
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Timer


def smoke(executable):
    with TemporaryDirectory(prefix="typecraft-test-") as directory:
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "COMSPEC", "SYSTEMDRIVE", "PATHEXT") if k in os.environ}
        if sys.platform == "win32":
            env.update(TYPECRAFT_WORKER_DIAGNOSTICS="1", USERPROFILE=directory, LOCALAPPDATA=directory, APPDATA=directory)
        env.update(HOME=directory, TMPDIR=directory, TEMP=directory, TMP=directory,
                   PATH=directory, OPENBLAS_NUM_THREADS="1")

        if sys.platform == "darwin":
            # Simulate a Mac without the build runner's OpenSSL files. No
            # provider network access or keychain credentials are required.
            subprocess.run([str(executable.resolve()), "--check-cloud-tls"], cwd=directory,
                           env=dict(env, SSL_CERT_FILE=str(Path(directory) / "missing.pem"),
                                    SSL_CERT_DIR=directory), check=True, timeout=60)

        def launch():
            return subprocess.Popen(
                [str(executable.resolve())], cwd=directory, env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
                text=True, encoding="utf-8",
            )

        def stop_tree(proc):
            if proc.poll() is None and sys.platform == "win32":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], check=False)
            if proc.poll() is None:
                proc.kill()

        with launch() as proc:
            timer = Timer(360, stop_tree, args=(proc,))
            timer.start()
            try:
                exercise(proc)
                if proc.wait(timeout=10) != 0:
                    raise RuntimeError("Worker exited unsuccessfully")
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()

        if sys.platform == "linux":
            with launch() as proc:
                try:
                    # A killed one-file loader must not orphan its Python child.
                    # Keep stdin open so the child can't exit just because of EOF.
                    print(json.dumps(dict(id="1", method="state", expectedRevision=0,
                                          projectId="smoke")), file=proc.stdin, flush=True)
                    if not select.select([proc.stdout], [], [], 45)[0]:
                        raise RuntimeError("Worker did not start")
                    if json.loads(proc.stdout.readline())["type"] != "result":
                        raise RuntimeError("Worker restart failed")
                finally:
                    proc.kill()
                proc.wait(timeout=10)
                if not select.select([proc.stdout], [], [], 10)[0] or proc.stdout.read(1):
                    raise RuntimeError("Worker survived loader termination")


def exercise(proc):
    def request(method, rev, *, key=None, **params):
        key = key or method
        frame = dict(id=key, method=method, projectId="smoke", expectedRevision=rev, **params)
        print(f"Testing {method} at revision {rev}", flush=True)
        print(json.dumps(frame), file=proc.stdin, flush=True)
        for line in proc.stdout:
            event = json.loads(line)
            if event["id"] != key or event["projectId"] != "smoke":
                raise RuntimeError("Unexpected worker reply")
            if event["type"] == "result":
                return event
            if event["type"] != "progress":
                raise RuntimeError(f"{method}: {event.get('message')}")
        raise RuntimeError(f"Worker stopped during {method}")

    first = request("prompt", 0, prompt="Create a geometric font called Vega")
    if not base64.b64decode(first["font"], validate=True).startswith(b"\x00\x01\x00\x00"):
        raise RuntimeError("Missing TrueType preview")
    for fmt, magic in (("otf", b"OTTO"), ("vttf", b"\x00\x01\x00\x00"), ("vwoff2", b"wOF2")):
        result = request("export", 1, key=fmt, format=fmt)
        if not base64.b64decode(result["font"], validate=True).startswith(magic):
            raise RuntimeError(f"Missing {fmt} export")
        report = result["validation"]
        if report["format"] != fmt or not report["checks"]:
            raise RuntimeError(f"Missing {fmt} validation")
    drawing = first["glyphs"]["R"]["current"]
    drawing["advance"] += 15
    edited = request("drawing", 1, glyph="R", drawing=drawing)
    archive = request("save", 2)["project"]
    request("reset", 2)
    reopened = request("open", 3, project=archive)
    if reopened["glyphs"]["R"]["current"]["advance"] != drawing["advance"]:
        raise RuntimeError("Saved glyph metrics changed")
    if reopened["document"] != edited["document"] or reopened["revision"] != 2:
        raise RuntimeError("Reopened project differs from original")
    web = request("export", 2, format="woff2")
    if not base64.b64decode(web["font"], validate=True).startswith(b"wOF2"):
        raise RuntimeError("Missing WOFF2 export")
    decorated = request("prompt", 2, key="theme", prompt="Make a Halloween font")
    points = [p for c in decorated["glyphs"]["H"]["current"]["contours"] for p in c["points"]]
    if min(p["y"] for p in points) > -80:
        raise RuntimeError("Packaged worker did not draw the Halloween drips")
    archive = Path(__file__).with_name("smoke.typecraft.b64").read_text(encoding="ascii").strip()
    proof = request("studio", 3, key="generated", action="open", project=archive)
    if proof["studio"]["letters"] != "HO" or proof["studio"]["revision"] != 0:
        raise RuntimeError("Missing original lettering proof")
    locked = request("studio", 3, key="lock", action="lock", letters="H", project=proof["project"])
    subset = request("studio", 3, key="subset", action="export", complete=False, project=locked["project"])
    if subset["studio"]["locks"] != "H" or subset["studio"]["revision"] != 1:
        raise RuntimeError("Missing saved lettering edit")
    if subset["font"] != proof["font"] or not base64.b64decode(subset["font"]).startswith(b"\x00\x01\x00\x00"):
        raise RuntimeError("Generated proof TTF changed during export")
    if request("export", 3, key="preset")["font"] != decorated["font"]:
        raise RuntimeError("Studio changed the current preset")
    request("shutdown", 3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    smoke(parser.parse_args().executable)
    print("Frozen worker passed preview, save, reopen, export and shutdown.")
