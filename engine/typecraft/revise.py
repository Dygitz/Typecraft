"""Open, refine and export original vector projects."""

import argparse
import json
import sys
from contextlib import ExitStack
from pathlib import Path

from . import project, provider
from .proof import _json
from .quality import inspect_font, require_export
from .vector import compile_vector
from .vector_history import VectorHistory


def _read(path):
    try:
        return json.loads(project.read_bytes(path).decode("utf-8"), object_pairs_hook=project._unique)
    except RecursionError as exc:
        raise ValueError("Proof nesting too deep") from exc


def from_proof(folder: Path) -> VectorHistory:
    path = folder / "locks.json"
    locks = _read(path) if path.exists() or path.is_symlink() else []
    if not isinstance(locks, list):
        raise ValueError("Expected a list of locked characters.")
    return VectorHistory(_read(folder / "source.json"), _read(folder / "brief.json"), locks)


def export(history: VectorHistory, folder: Path, *, complete: bool = False) -> dict:
    """Write the current source and TTF, excluding all prompts and edit history."""
    source, brief, locks, _ = history.current()
    font = compile_vector(source)
    report = inspect_font(font, expected="".join(source["glyphs"]), complete=complete)
    require_export(report)
    with ExitStack() as cleanup:
        folder.mkdir(mode=0o700)
        cleanup.callback(folder.rmdir)
        for name, data in [("source.json", _json(source)), ("brief.json", _json(brief)),
                           ("locks.json", _json(locks)), ("quality.json", _json(report)),
                           ("proof.ttf", font)]:
            path = folder / name
            with path.open("xb") as stream:
                cleanup.callback(path.unlink, missing_ok=True)
                stream.write(data)
        cleanup.pop_all()
    return report


def apply_review(history, folder, letters, expected_revision):
    """Import an approved set of replacements without resetting the project."""
    source, brief, locks, revision = history.current()
    if revision != expected_revision:
        raise ValueError("This review is for an older revision.")
    reviewed, direction, protected, _ = from_proof(folder).current()
    if (direction != brief or protected != locks or source["family"] != reviewed["family"]
            or source["glyphs"].keys() != reviewed["glyphs"].keys()):
        raise ValueError("The proof must match family, brief, locks and coverage.")
    changed = {c: g for c, g in reviewed["glyphs"].items() if g != source["glyphs"][c]}
    if set(letters) != changed.keys() or len(letters) != len(changed):
        raise ValueError("Approve exactly the characters changed in the review.")
    history.apply(changed, expected_revision=expected_revision)


def _run(args):
    path = args.project
    if path.suffix.lower() != ".typecraft":
        raise ValueError("Choose a .typecraft file")
    action = args.action
    if action == "new":
        history = from_proof(args.folder)
        project.save(path, history, exclusive=True)
        return history

    original = project.read_bytes(path)
    history = project.loads(original, allow_generated=True)
    if not isinstance(history, VectorHistory):
        raise ValueError("Open preset projects in the studio or python -m typecraft.")
    revision = history.revision
    if action == "export":
        report = export(history, args.folder, complete=not args.proof)
        label = "Subset proof" if args.proof else "Complete ASCII"
        print(f"{label}. Review {len(report['warnings'])} warning(s) in {args.folder / 'quality.json'}.")
        return history
    if action == "edit":
        config = {"kind": args.kind, "endpoint": args.endpoint, "model": args.model}
        provider._validate(config)
        print(f"Sending prompt, brief and selected drawings to {args.endpoint}. "
              "Up to two HTTP attempts. Charges may apply.", file=sys.stderr, flush=True)
        history.edit(args.letters, args.prompt, config, expected_revision=revision)
    elif action == "apply":
        apply_review(history, args.folder, args.letters, args.revision)
    elif action in ("lock", "unlock"):
        keys = set(args.letters)
        if not keys or not keys <= history.source["glyphs"].keys():
            raise ValueError("Select characters present in the font.")
        locks = history.locks | keys if action == "lock" else history.locks - keys
        history.set_locks(sorted(locks), expected_revision=revision)
    elif action == "undo":
        history.undo(expected_revision=revision)
    elif action == "redo":
        history.redo(expected_revision=revision)

    # Serialize the compare-and-replace section across competing CLI writes.
    # Never hold this guard while the provider runs.
    guard = path.with_suffix(path.suffix + ".lock")
    try:
        with guard.open("xb"):
            pass
    except FileExistsError as exc:
        raise ValueError("Another writer holds the project lock.") from exc
    try:
        project.save(path, history, expected_bytes=original, include_chat=args.include_prompts)
    finally:
        guard.unlink(missing_ok=True)
    return history


def main(argv=None):
    parser = argparse.ArgumentParser(description="Revise a generated Typecraft font.")
    commands = parser.add_subparsers(dest="action", required=True)
    new = commands.add_parser("new", help="Start from a proof directory")
    new.add_argument("folder", type=Path)
    new.add_argument("project", type=Path)
    out = commands.add_parser("export", help="Write the current font to a new directory")
    out.add_argument("project", type=Path)
    out.add_argument("folder", type=Path)
    out.add_argument("--proof", action="store_true", help="Allow an intentional subset of printable ASCII")
    for action in ("undo", "redo", "lock", "unlock", "edit", "apply"):
        cmd = commands.add_parser(action)
        cmd.add_argument("project", type=Path)
        cmd.add_argument("--include-prompts", action="store_true",
                         help="Keep successful prompts, including previously saved prompts")
        if action == "apply":
            cmd.add_argument("folder", type=Path)
            cmd.add_argument("--revision", type=int, required=True, help="Revision used for review")
        if action in ("lock", "unlock", "edit", "apply"):
            cmd.add_argument("letters")
        if action == "edit":
            cmd.add_argument("--prompt", required=True)
            cmd.add_argument("--kind", choices=("local", "cloud"), required=True)
            cmd.add_argument("--endpoint", required=True)
            cmd.add_argument("--model", required=True)
    args = parser.parse_args(argv)
    try:
        history = _run(args)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))
    print(f"Revision {history.revision}, {len(history.source['glyphs'])} glyphs, "
          f"{len(history.locks)} locked.")


if __name__ == "__main__":
    main()
