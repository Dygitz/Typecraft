"""Build a native, self-contained worker using the active engine environment."""

import argparse
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

from ots import OTS_SANITIZE

from notices import write_notices

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def freeze(output, notices):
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
            "--add-binary", f"{OTS_SANITIZE}:ots",
            "--collect-submodules", "fontTools.ttLib.tables",
            "--collect-submodules", "keyring.backends", "--copy-metadata", "keyring",
            str(HERE / "entry.py"),
        ], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--notices", type=Path, default=HERE.parent / "notices")
    args = parser.parse_args()
    freeze(args.output, args.notices)
