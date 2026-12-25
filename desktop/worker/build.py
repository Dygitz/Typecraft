"""Build a native, self-contained worker using the active engine environment."""

import argparse
import os
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

from entry import sanitizer_path
from notices import write_notices

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def freeze(output, notices):
    env = os.environ.copy()
    vendor = ROOT / "vendor"
    sources = [vendor / "punchcutter/skills/punchcutter/scripts", vendor / "fontcel"]
    if all(path.is_dir() for path in sources):
        # Avoid passing POSIX paths to Windows Python via a CI shell.
        env["PYTHONPATH"] = os.pathsep.join(map(str, sources))
        sys.path[:0] = map(str, sources)
    for module in ("pc.build", "fontcel.ufo"):
        if find_spec(module) is None:
            raise RuntimeError(f"Missing {module}. Follow docs/compiler.md before freezing.")
    write_notices(ROOT, notices)
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="typecraft-freeze-") as tmp:
        # FontTools loads tables by name, and keyring discovers OS backends
        # through entry points. Bundle only engine imports from the checkouts.
        subprocess.run([
            sys.executable, "-m", "PyInstaller", "--onefile", "--noupx",
            "--workpath", tmp, "--specpath", tmp, "--distpath", str(output.parent),
            "--name", output.name, "--paths", str(ROOT / "engine"),
            "--add-binary", f"{sanitizer_path()}:ots",
            "--hidden-import", "fontcel.designspace",
            "--collect-submodules", "fontTools.varLib",
            "--collect-submodules", "fontTools.cffLib",
            "--collect-submodules", "fontTools.encodings",
            "--collect-submodules", "fontTools.ttLib.tables",
            "--collect-submodules", "keyring.backends", "--copy-metadata", "keyring",
            str(HERE / "entry.py"),
        ], check=True, env=env)
    if not output.is_file():
        raise RuntimeError(f"Expected a worker executable at {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--notices", type=Path, default=HERE.parent / "notices")
    args = parser.parse_args()
    freeze(args.output, args.notices)
