"""Stateless original lettering operations. Only the caller accepts a preview."""

import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import expand, project, proof, provider, quality
from .revise import from_proof
from .vector import compile_vector
from .vector_history import VectorHistory

_FIELDS = {
    "new": {"family", "sample", "prompt", "provider"},
    "open": {"project"},
    "edit": {"project", "letters", "prompt", "provider"},
    "expand": {"project", "provider", "batches"},
    "lock": {"project", "letters"},
    "unlock": {"project", "letters"},
    "undo": {"project"},
    "redo": {"project"},
    "export": {"project", "complete"},
}


def validate(request, base):
    action = request.get("action")
    if (not isinstance(action, str) or action not in _FIELDS
            or request.keys() != base | {"action"} | _FIELDS[action]):
        raise ValueError("Unknown studio action or incorrect fields.")
    if "provider" in request:
        provider._validate(request["provider"])
    if "project" in request and not isinstance(request["project"], str):
        raise ValueError("Expected base64 project data.")
    if "letters" in request:
        letters = request["letters"]
        if not isinstance(letters, str) or not 1 <= len(letters) <= 256 or len(set(letters)) != len(letters):
            raise ValueError("Select distinct characters.")
    if action == "expand" and (type(request["batches"]) is not int or not 1 <= request["batches"] <= 24):
        raise ValueError("Choose 1 to 24 batches.")
    if action == "export" and type(request["complete"]) is not bool:
        raise ValueError("Choose a subset proof or a complete font.")


def _expand(history, request, cancelled, progress):
    source, brief, locks, rev = history.current()
    approved = source["glyphs"]
    missing = expand._missing(approved)
    if not missing:
        raise ValueError("All printable ASCII characters are already present.")

    def stage(status):
        progress(f"{len(status['covered'])} of {len(expand.COVERAGE)} characters")

    with TemporaryDirectory() as directory:
        proof_dir = Path(directory)
        for name, value in (("source", source), ("brief", brief), ("locks", locks)):
            (proof_dir / f"{name}.json").write_bytes(proof._json(value))
        output = proof_dir / "expanded"
        expand.expand_proof(proof_dir, request["provider"], output=output, max_batches=request["batches"],
                            cancelled=cancelled, progress=stage)
        generated = json.loads((output / "source.json").read_bytes())["glyphs"]
        history.extend({c: generated[c] for c in missing if c in generated}, expected_revision=rev)


def _update(history, request, cancelled, progress):
    action = request["action"]
    rev = history.revision
    if action == "edit":
        progress("Redrawing selected characters")
        history.edit(request["letters"], request["prompt"], request["provider"],
                     expected_revision=rev, cancelled=cancelled)
    elif action == "expand":
        _expand(history, request, cancelled, progress)
    elif action in ("lock", "unlock"):
        selected = set(request["letters"])
        if not selected <= history.source["glyphs"].keys():
            raise ValueError("Select characters in this font.")
        locks = history.locks | selected if action == "lock" else history.locks - selected
        history.set_locks(sorted(locks), expected_revision=rev)
    elif action == "undo":
        history.undo(expected_revision=rev)
    elif action == "redo":
        history.redo(expected_revision=rev)


def _timeline(history):
    rows = [{"revision": 0, "label": "Original proof"}]
    for rev, event in enumerate(history.snapshot()["events"], 1):
        if "glyphs" in event:
            label = "Redrew " + "".join(event["glyphs"])
        elif "add" in event:
            label = f"Added {len(event['add'])} characters"
        elif "locks" in event:
            label = f"Updated locks ({len(event['locks'])})"
        else:
            label = event["action"].capitalize()
        rows.append({"revision": rev, "label": label})
    return rows


def _consistency(ttf, brief, glyphs):
    # Recompute design warnings on reopen, after revisions and after undo.
    letters = "".join(c for c in expand.COVERAGE if c in glyphs)
    for item in expand._review(ttf, brief, letters, glyphs):
        code = item["code"]
        affected = item["character"]
        if code == "duplicate":
            affected += item["other"]
            message = "These two characters have identical ink. Check the drawings."
        elif code == "curves":
            message = "Check the straight sides against the other rounded letters."
        else:
            label = code.replace("_", " ")
            message = f"Measured {label} is {item['actual']} units. Compare with the target of {item['target']}."
        yield dict(code=code, message=message, glyphs=affected, severity="warning")


def run(request, *, cancelled, progress):
    action = request["action"]
    if action == "new":
        with TemporaryDirectory() as directory:
            output = Path(directory) / "proof"
            proof.generate_proof(request["prompt"], request["provider"], family=request["family"],
                                 sample=request["sample"], output=output, cancelled=cancelled,
                                 progress=progress)
            history = from_proof(output)
    else:
        data = base64.b64decode(request["project"], validate=True)
        history = project.loads(data, allow_generated=True)
        if not isinstance(history, VectorHistory):
            raise ValueError("Choose an original lettering project.")
        _update(history, request, cancelled, progress)

    if cancelled():
        raise provider.ProviderError("Request cancelled.")
    progress("Checking the font")
    source, brief, locks, revision = history.current()
    glyphs = source["glyphs"]
    letters = "".join(glyphs)
    ttf = compile_vector(source)
    report = quality.inspect_font(ttf, expected=letters, complete=request.get("complete", False))
    if action == "export":
        quality.require_export(report)
    issues = [dict(issue, severity=level) for level in ("error", "warning")
              for issue in report[level + "s"]]
    if not report["errors"]:
        issues.extend(_consistency(ttf, brief, glyphs))
    view = dict(family=source["family"], brief=brief, glyphs=glyphs, letters=letters, locks="".join(locks),
                references=expand.reference_letters(glyphs), missing=expand._missing(glyphs),
                revision=revision, history=_timeline(history), canUndo=history.can_undo,
                canRedo=history.can_redo, issues=issues)
    return project.dumps(history), ttf, view
