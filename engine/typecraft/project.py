"""Portable, data-only Typecraft projects. No extraction or external lookups."""

import io
import json
import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from zlib import error as ZlibError

from .document import Document, History, StaleRevision
from .prompt import plan
from .vector_history import VectorHistory

VERSION = 3
VECTOR_VERSION = 4
MAX_BYTES = 2 * 1024 * 1024
MAX_EVENTS = 1024
_MANIFEST = "manifest.json"
_ENGINES = {
    "punchcutter": "1aa63e9aeb9e05c41bb7cd59f6a42a1fb36ccedc",
    "fontcel": "6387bc133c3f42f2022283b4dd554751f814d28f",
}


class GeneratedProject(ValueError):
    """A preset reader was given an original lettering archive."""


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate project field")
    return result


def _replay(data: bytes, *, allow_generated=False) -> History | VectorHistory:
    try:
        obj = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except RecursionError as exc:
        raise ValueError("Project nesting too deep") from exc
    if not isinstance(obj, dict) or type(obj.get("version")) is not int:
        raise ValueError("Missing Typecraft schema version")
    generated = obj["version"] == VECTOR_VERSION
    if generated and not allow_generated:
        raise GeneratedProject("Open generated project version 4 with python -m typecraft.revise")
    if not generated and obj["version"] not in (1, 2, VERSION):
        raise ValueError(f"Unsupported Typecraft schema version {obj['version']}")
    if obj.get("engines") != _ENGINES:
        raise ValueError("Incompatible engine versions")
    events = obj.get("events")
    if (not isinstance(events, list) or len(events) > MAX_EVENTS
            or type(obj.get("revision")) is not int or obj["revision"] != len(events)):
        raise ValueError("Invalid revision count")
    if generated:
        return VectorHistory.replay(obj)
    fields = {"version", "engines", "initial", "events", "revision"}
    if obj.keys() - {"chat"} != fields:
        raise ValueError("Unexpected project fields")
    history = History(Document.from_dict(obj["initial"]))
    if obj["version"] < 3 and history.current.decorations:
        raise ValueError("Decorations require project version 3")
    if obj["version"] == 1 and history.current.locks:
        raise ValueError("Drawings require project version 2")
    chat = obj.get("chat", [])
    if not isinstance(chat, list) or len(chat) > len(events):
        raise ValueError("Invalid project chat")
    prompts = {}
    for turn in chat:
        if (not isinstance(turn, dict) or turn.keys() != {"revision", "prompt"}
                or type(turn["revision"]) is not int or not 1 <= turn["revision"] <= len(events)
                or turn["revision"] in prompts or not isinstance(turn["prompt"], str)):
            raise ValueError("Invalid prompt record")
        prompts[turn["revision"]] = turn["prompt"]

    for i, event in enumerate(events):
        prompt = prompts.get(i + 1)
        if not isinstance(event, dict):
            raise ValueError("Invalid project event")
        if event.keys() == {"action", "operations"} and event["action"] == "apply":
            operations = event["operations"]
            if obj["version"] < 3 and isinstance(operations, list) and any(
                isinstance(op, dict) and op.get("op") in ("decorate", "clear") for op in operations
            ):
                raise ValueError("Decorations require project version 3")
            if obj["version"] == 1 and isinstance(operations, list) and any(
                isinstance(op, dict) and op.get("op") == "drawing" for op in operations
            ):
                raise ValueError("Drawings require project version 2")
            # Only a successful offline edit may supply chat. Never persist a raw
            # transcript containing configuration, paths or failed instructions.
            if prompt is not None and plan(prompt, history.current.to_dict()) != operations:
                raise ValueError("Prompt does not match its edit")
            history.apply(operations, expected_revision=i, prompt=prompt)
        elif prompt is not None:
            raise ValueError("Unexpected prompt on history navigation")
        elif event == {"action": "reset"}:
            history.reset(expected_revision=i)
        elif event == {"action": "undo"}:
            history.undo(expected_revision=i)
        elif event == {"action": "redo"}:
            history.redo(expected_revision=i)
        elif event.keys() == {"action", "revision"} and event["action"] == "restore":
            history.restore(event["revision"], expected_revision=i)
        else:
            raise ValueError("Unknown project event")
        if history.revision != i + 1:
            raise ValueError("Project contains a no-op revision")
    return history


def _manifest(history: History | VectorHistory, include_chat: bool) -> bytes:
    version = VECTOR_VERSION if isinstance(history, VectorHistory) else VERSION
    obj = {"version": version, "engines": _ENGINES, **history.snapshot(include_chat=include_chat)}
    data = json.dumps(obj, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(data) > MAX_BYTES:
        raise ValueError("Project manifest exceeds 2 MiB")
    _replay(data, allow_generated=True)
    return data


def dumps(history: History | VectorHistory, *, include_chat: bool = False) -> bytes:
    """Serialize a validated history. Omit prompts unless explicitly requested."""
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(_MANIFEST, _manifest(history, include_chat))
    if buffer.tell() > MAX_BYTES:
        raise ValueError("Project archive exceeds 2 MiB")
    return buffer.getvalue()


def loads(data: bytes, *, allow_generated=False) -> History | VectorHistory:
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        raise ValueError("Expected at most 2 MiB of project bytes")
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            if len(archive.infolist()) != 1:
                raise ValueError("Expected a single project manifest")
            entry = archive.infolist()[0]
            if (entry.orig_filename != _MANIFEST or entry.file_size > MAX_BYTES
                    or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                    or entry.flag_bits & 1 or stat.S_ISLNK(entry.external_attr >> 16)):
                raise ValueError("Invalid Typecraft archive entry")
            manifest = archive.read(entry)
    except (BadZipFile, ZlibError, RuntimeError, EOFError) as exc:
        raise ValueError("Invalid Typecraft ZIP archive") from exc
    return _replay(manifest, allow_generated=allow_generated)


def read_bytes(source: Path) -> bytes:
    if source.is_symlink() or not source.is_file():
        raise ValueError("Expected a regular project file or manifest")
    with source.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Project exceeds 2 MiB")
    return data


def load(path: Path, *, allow_generated=False) -> History | VectorHistory:
    """Read an archive or its unpacked manifest without following entry links."""
    if path.is_dir():
        return _replay(read_bytes(path / _MANIFEST), allow_generated=allow_generated)
    return loads(read_bytes(path), allow_generated=allow_generated)


def save(path: Path, history: History | VectorHistory, *, directory: bool = False,
         include_chat: bool = False, expected_bytes: bytes | None = None,
         exclusive: bool = False) -> None:
    """Publish a complete archive or directory manifest in one filesystem operation."""
    if path.is_symlink():
        raise ValueError("Choose a project destination without a symbolic link")
    if directory:
        data = _manifest(history, include_chat)
        path.mkdir(exist_ok=True)
        target = path / _MANIFEST
    else:
        if path.suffix.lower() != ".typecraft":
            raise ValueError("Choose a .typecraft filename")
        data = dumps(history, include_chat=include_chat)
        target = path
    if target.is_symlink():
        raise ValueError("Cannot overwrite a symbolic link")
    if target.exists() and not exclusive:
        # Refuse to clobber corrupt data or a different project kind.
        previous = load(path, allow_generated=isinstance(history, VectorHistory))
        if type(previous) is not type(history):
            raise ValueError("Cannot replace a different kind of project")
    with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            if expected_bytes is not None and read_bytes(target) != expected_bytes:
                raise StaleRevision("The project changed on disk. Reopen and retry.")
            if exclusive:
                # Publish the fully written file only if the path is still unused.
                os.link(name, target)
            else:
                os.replace(name, target)
        finally:
            name.unlink(missing_ok=True)
