"""Collect the active worker build's wheel notices for the desktop resources."""

import sys
import sysconfig
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def dependencies(files):
    # Traverse only the requested distributions, even on a shared build host.
    pending = [Requirement(line) for path in files for line in path.read_text().splitlines()
               if line.strip() and not line.startswith("#")]
    found = {}
    while pending:
        req = pending.pop()
        name = canonicalize_name(req.name)
        if name in found or (req.marker and not req.marker.evaluate()):
            continue
        dist = metadata.distribution(req.name)
        if dist.version not in req.specifier:
            raise RuntimeError(f"Expected {req}, found {dist.version}")
        found[name] = dist
        pending.extend(Requirement(item) for item in (dist.requires or []))
    return [found[key] for key in sorted(found)]


def write_notices(root, destination):
    from fontcel import __file__ as fontcel
    licenses = [Path(sysconfig.get_path("stdlib")) / "LICENSE.txt",
                Path(sys.base_prefix) / "LICENSE.txt",
                Path("/usr/share/doc/python3.12/copyright")]
    python_license = next((path for path in licenses if path.is_file()), None)
    if not python_license:
        raise RuntimeError("Python distribution license file missing")
    texts = [(root / "LICENSE").read_text(encoding="utf-8"),
             (root / "THIRD_PARTY.md").read_text(encoding="utf-8"),
             Path(fontcel).with_name("THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8"),
             f"Python {sys.version.split()[0]}\n{python_license.read_text(encoding='utf-8')}"]
    for dist in dependencies([root / "requirements-engine.txt", root / "requirements-provider.txt",
                              Path(__file__).with_name("requirements.txt")]):
        texts.append(f"--- {dist.name} {dist.version} ---")
        files = [f for f in (dist.files or []) if f.parts[0].endswith(".dist-info")
                 and (f.name.lower().startswith(("license", "copying", "notice"))
                      or "licenses" in f.parts)]
        if not files:
            raise RuntimeError(f"Missing wheel notices for {dist.name}")
        texts.extend(f.locate().read_text(encoding="utf-8", errors="replace") for f in sorted(files, key=str))
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "worker.txt").write_text("\n\n".join(texts), encoding="utf-8", newline="\n")
