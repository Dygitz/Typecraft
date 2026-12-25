"""Grow an approved proof in bounded batches with local recovery checkpoints."""

import argparse
import io
import json
import os
import re
import string
import sys
from pathlib import Path
from statistics import median
from tempfile import NamedTemporaryFile

from . import provider
from .director import validate_brief
from .proof import _DRAW, _json
from .vector import compile_vector

COVERAGE = string.ascii_uppercase + string.ascii_lowercase + string.digits + string.punctuation
_BATCH = 4
_MAX_BATCHES = (len(COVERAGE) + _BATCH - 1) // _BATCH
_MAX_BYTES = 4 * 1024 * 1024
_SYSTEM = _DRAW + """
'letters' can also contain digits, punctuation and symbols. Escape quote and
backslash keys as JSON requires. Study the supplied approved reference paths,
including the stems, bowl curvature, terminal shapes and width relationships.
Match the brief's metrics, allowing slight overshoot on round shapes. Use
the same motif language across the family. Preserve recognizability, including
at small sizes. Return only the requested new glyphs, never the references."""


def _read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular {path.name} file.")
    with path.open("rb") as stream:
        data = stream.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError(f"{path.name} exceeds 4 MiB.")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=provider._unique)
    except (ValueError, RecursionError):
        raise ValueError(f"Invalid JSON in {path.name}.") from None


def _seed(proof):
    brief = validate_brief(_read(proof / "brief.json"))
    source = _read(proof / "source.json")
    if (not isinstance(source, dict) or source.keys() != {"family", "glyphs"}
            or not isinstance(source["glyphs"], dict) or not source["glyphs"]
            or not source["glyphs"].keys() <= set(COVERAGE)):
        raise ValueError("Expected a nonempty printable ASCII proof.")
    path = proof / "locks.json"
    locks = _read(path) if path.exists() or path.is_symlink() else []
    if (not isinstance(locks, list) or len(locks) > len(source["glyphs"])
            or any(not isinstance(c, str) or c not in source["glyphs"] for c in locks)
            or len(locks) != len(set(locks))):
        raise ValueError("Locks must list distinct approved characters.")
    return {"version": 1, "brief": brief, "approved": source, "locks": locks}


def reference_letters(approved):
    """Return the exact reference sequence for both disclosure and generation."""
    order = dict.fromkeys("HOno" + COVERAGE)
    return "".join(c for c in order if c in approved)[:_BATCH]


def _missing(glyphs):
    return "".join(c for c in COVERAGE if c not in glyphs)


def _resume(folder, seed):
    state = _read(folder / "checkpoint.json")
    if (not isinstance(state, dict) or state.keys() != seed.keys() | {"generated", "missing"}
            or type(state["version"]) is not int or any(state[k] != v for k, v in seed.items())):
        raise ValueError("Checkpoint does not match this approved proof.")
    generated = state["generated"]
    remaining = _missing(seed["approved"]["glyphs"])
    if (not isinstance(generated, dict) or set(generated) != set(remaining[:len(generated)])
            or state["missing"] != remaining[len(generated):]
            or (state["missing"] and len(generated) % _BATCH)):
        raise ValueError("Invalid checkpoint coverage.")
    return generated


def _checkpoint(output, state):
    # A cancelled write cannot replace the last valid batch with partial JSON.
    with NamedTemporaryFile(dir=output, delete=False) as stream:
        path = Path(stream.name)
        try:
            stream.write(_json(state))
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(path, output / "checkpoint.json")
        finally:
            stream.close()
            path.unlink(missing_ok=True)


def _stem(mask, top, target):
    # Sample the left stem away from terminals and horizontal joins.
    width, rows = mask.size
    pixels = bytes(mask)
    samples = []
    for fraction in (0.25, 0.35, 0.60, 0.70):
        row = round(-top - fraction * target / 4)
        if 0 <= row < rows:
            run = re.search(b"[\x80-\xff]+", pixels[row * width:(row + 1) * width])
            if run:
                samples.append(4 * len(run[0]))
    return median(samples) if samples else None


def _review(ttf, brief, characters, approved):
    """Measure actual ink at 250 ppem. Report heuristic warnings, never autocorrect."""
    from fontTools.ttLib import TTFont
    from PIL import ImageFont

    metrics = brief["metrics"]
    font = ImageFont.truetype(io.BytesIO(ttf), 250)
    issues = []
    round_shapes = "COGQSceos0689"
    with TTFont(io.BytesIO(ttf)) as face:
        cmap = face.getBestCmap()
        outlines = face["glyf"]
        curved = {c for c in characters if c in round_shapes and
                  any(not flag & 1 for flag in outlines[cmap[ord(c)]].flags)}
    seen = {}
    for char in characters:
        mask, (_, top) = font.getmask2(char, mode="L", anchor="ls")
        bounds = mask.getbbox()
        if not bounds:
            raise ValueError(f"No visible ink for {char!r}.")
        # Exact matches can be intentional (for example O and zero).
        shape = (mask.size, bytes(mask))
        if shape in seen:
            issues.append({"character": char, "code": "duplicate", "other": seen[shape]})
        seen[shape] = char
        if not char.isalnum():
            continue

        def flag(code, actual, target):
            issues.append({"character": char, "code": code, "actual": actual, "target": target})

        height = -4 * (top + bounds[1])
        line = "cap_height" if not char.islower() else (
            "ascender" if char in "bdfhkl" else "x_height")
        target = metrics[line]
        if char not in "ijt" and abs(height - target) > 0.12 * target:
            flag(line, height, target)
        elif char in round_shapes and height > target + 32:
            flag("overshoot", height - target, 16)
        if char in round_shapes and char not in curved and curved.intersection(approved):
            flag("curves", False, True)

        advance = round(font.getlength(char) * 4)
        if char not in "Iijl1ft" and not 0.45 * metrics["advance"] <= advance <= 1.8 * metrics["advance"]:
            flag("advance", advance, metrics["advance"])

        if char in "BEFHIKLMNPRUbhklmnpru":
            stem = _stem(mask, top, target)
            if stem and abs(stem - metrics["stem"]) > max(12, 0.40 * metrics["stem"]):
                flag("stem", stem, metrics["stem"])
    return issues


def expand_proof(proof: Path, config: dict | None, *, output: Path, resume: Path | None = None,
                 max_batches: int = 1, cancelled=lambda: False, progress=lambda status: None) -> dict:
    """Build a new proof directory. Pass the prior output as resume after interruption."""
    if type(max_batches) is not int or not 0 <= max_batches <= _MAX_BATCHES:
        raise ValueError(f"Choose 0 to {_MAX_BATCHES} batches.")
    seed = _seed(proof)
    added = _resume(resume, seed) if resume is not None else {}
    source = seed["approved"]
    approved = source["glyphs"]
    refs = {c: approved[c] for c in reference_letters(approved)}
    output.mkdir(mode=0o700)
    for count in range(max_batches + 1):
        if cancelled():
            raise provider.ProviderError("Expansion cancelled.")
        current = {"family": source["family"], "glyphs": approved | added}
        ttf = compile_vector(current)
        glyphs = current["glyphs"]
        missing = _missing(glyphs)
        covered = "".join(c for c in COVERAGE if c in glyphs)
        issues = _review(ttf, seed["brief"], covered, approved)
        if cancelled():
            raise provider.ProviderError("Expansion cancelled.")
        _checkpoint(output, {**seed, "generated": added, "missing": missing})
        status = {"batches": count, "approved": "".join(sorted(approved)),
                  "covered": covered, "missing": missing}
        progress(status.copy())
        if cancelled():
            raise provider.ProviderError("Expansion cancelled.")
        if not missing or count == max_batches:
            break

        targets = missing[:_BATCH]
        context = {"brief": seed["brief"], "references": refs, "letters": targets,
                   "prompt": "Extend this approved design to the requested characters."}
        response = provider._complete(config, _SYSTEM, context, cancelled=cancelled)
        if cancelled():
            raise provider.ProviderError("Expansion cancelled.")
        if (response.keys() != {"glyphs"} or not isinstance(response["glyphs"], dict)
                or response["glyphs"].keys() != set(targets)):
            raise provider.ProviderError(f"Expected only the requested characters {targets!r}.")
        added.update(response["glyphs"])

    report = {**status, "issues": issues}
    for filename, data in [
        ("source.json", _json(current)), ("brief.json", _json(seed["brief"])),
        ("locks.json", _json(seed["locks"])), ("report.json", _json(report)), ("proof.ttf", ttf),
    ]:
        with (output / filename).open("xb") as stream:
            stream.write(data)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Expand an approved proof in batches of four.")
    parser.add_argument("--proof", type=Path, required=True, help="Original approved directory")
    parser.add_argument("--output", type=Path, required=True, help="New destination directory")
    parser.add_argument("--resume", type=Path, help="Prior output containing checkpoint.json")
    parser.add_argument("--max-batches", type=int, default=1, help="0 for offline export, 1–24 for generation")
    parser.add_argument("--kind", choices=("local", "cloud"))
    parser.add_argument("--endpoint")
    parser.add_argument("--model")
    args = parser.parse_args(argv)

    def progress(status):
        print(f"{len(status['covered'])}/{len(COVERAGE)} drawn. Missing {status['missing']!r}.",
              file=sys.stderr, flush=True)

    config = {"kind": args.kind, "model": args.model, "endpoint": args.endpoint}
    try:
        if args.max_batches > 0:
            provider._validate(config)
            print(f"Sending brief, up to four approved outlines and target characters to {args.endpoint}. "
                  f"Up to {args.max_batches} calls and {2 * args.max_batches} HTTP attempts. "
                  "Provider charges may apply.", file=sys.stderr, flush=True)
        result = expand_proof(args.proof, config, output=args.output, resume=args.resume,
                              max_batches=args.max_batches, progress=progress)
    except KeyboardInterrupt:
        parser.exit(130, "Cancelled. Resume from the last successful checkpoint.\n")
    except (ValueError, RuntimeError, OSError) as exc:
        parser.error(str(exc))
    print(f"Review {len(result['issues'])} warning(s) in {args.output / 'report.json'}.")
    print(args.output / "proof.ttf")


if __name__ == "__main__":
    main()
