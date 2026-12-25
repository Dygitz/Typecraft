"""Immutable font recipes and an in-memory, optimistic revision history."""

import re
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from threading import Lock
from types import MappingProxyType
from typing import Literal, TypedDict

from . import decoration
from .glyphs import LockedDrawing, check_letter, locks_from_dict

PRESETS = frozenset({
    "geometric", "grotesque", "humanist", "rounded",
    "slab", "technical", "condensed", "contrast",
})
_LIMITS = {
    "stem": (40, 130),
    "width": (0.7, 1.3),
    "soften": (0, 0.32),
    "spacing": (0.7, 1.4),
    "roundness": (0.5, 0.78),
    "contrast": (0, 0.55),
    "slant": (0, 15),
}
_GLYPH_LIMITS = {"slant": (-30, 30), "advance": (-200, 200)}
_MAX_OVERRIDES = 256


class SetParameter(TypedDict):
    op: Literal["set"]
    key: str
    value: str | int | float


class EditGlyph(TypedDict):
    op: Literal["glyph"]
    glyph: str
    action: Literal["slant", "advance"]
    value: int | float


class SetDrawing(TypedDict):
    op: Literal["drawing"]
    glyph: str
    drawing: dict | None


class Decorate(TypedDict, total=False):
    op: Literal["decorate", "clear"]
    target: str
    effect: str
    size: int | float
    path: str


Operation = SetParameter | EditGlyph | SetDrawing | Decorate


def _number(key: str, value: object, limits: dict) -> None:
    if not isinstance(key, str) or key not in limits:
        raise ValueError(f"Unknown parameter {key!r}")
    low, high = limits[key]
    # Exact types exclude booleans. The closed interval also excludes NaN and infinity.
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{key} must be between {low} and {high}")


def _parameter(key: str, value: object) -> None:
    if key == "family":
        if (
            not isinstance(value, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 -]{0,47}", value)
            or value.endswith(" ")
        ):
            raise ValueError("Invalid font family name")
    elif key == "preset":
        if not isinstance(value, str) or value not in PRESETS:
            raise ValueError("Unknown preset")
    elif key == "a":
        if value not in ("single", "double"):
            raise ValueError("Expected a single or double storey a")
    else:
        _number(key, value, _LIMITS)


def _override(item: Mapping) -> Mapping:
    if not isinstance(item, Mapping):
        raise ValueError("Expected a glyph override object")
    item = dict(item)
    if item.keys() != {"glyph", "op", "value"}:
        raise ValueError("Expected a glyph, op and value")
    if not isinstance(item["glyph"], str) or not re.fullmatch("[a-zA-Z]", item["glyph"]):
        raise ValueError("Expected a single Latin letter A-Z or a-z")
    _number(item["op"], item["value"], _GLYPH_LIMITS)
    return MappingProxyType(item)


@dataclass(frozen=True, slots=True)
class Document:
    """Only explicit settings are stored, so unspecified values follow the preset."""

    family: str
    preset: str = "geometric"
    design: Mapping[str, str | int | float] = field(default_factory=dict)
    overrides: tuple[Mapping, ...] = ()
    locks: Mapping[str, LockedDrawing] = field(default_factory=dict)
    decorations: tuple[Mapping, ...] = ()

    def __post_init__(self) -> None:
        _parameter("family", self.family)
        _parameter("preset", self.preset)
        if not isinstance(self.design, Mapping):
            raise ValueError("Expected a design object")
        design = dict(self.design)
        for key, value in design.items():
            if key in ("family", "preset"):
                raise ValueError(f"{key} belongs at the top level")
            _parameter(key, value)
        if not isinstance(self.overrides, tuple) or len(self.overrides) > _MAX_OVERRIDES:
            raise ValueError("Expected up to 256 overrides")
        if not isinstance(self.locks, Mapping) or any(
            not isinstance(lock, LockedDrawing) or lock.char != char or lock.after > len(self.overrides)
            for char, lock in self.locks.items()
        ):
            raise ValueError("Invalid drawing map")
        object.__setattr__(self, "locks", MappingProxyType(dict(self.locks)))
        if not isinstance(self.decorations, tuple):
            raise ValueError("Expected a tuple of decoration layers")
        object.__setattr__(self, "decorations", decoration.layers(list(self.decorations)))
        object.__setattr__(self, "design", MappingProxyType(design))
        object.__setattr__(self, "overrides", tuple(map(_override, self.overrides)))

    @classmethod
    def from_dict(cls, obj: dict) -> "Document":
        if (
            not isinstance(obj, dict)
            or "family" not in obj
            or obj.keys() - {"family", "preset", "design", "overrides", "locks", "decorations"}
        ):
            raise ValueError("Invalid document fields")
        overrides = obj.get("overrides", [])
        if not isinstance(overrides, list):
            raise ValueError("Expected an array of overrides")
        return cls(
            obj["family"], obj.get("preset", "geometric"),
            obj.get("design", {}), tuple(overrides),
            locks_from_dict(obj.get("locks", {}), len(overrides)),
            decoration.layers(obj.get("decorations", [])),
        )

    def to_dict(self) -> dict:
        obj = self._recipe()
        if self.decorations:
            obj["decorations"] = [dict(edit) for edit in self.decorations]
        if self.locks:
            obj["locks"] = {char: lock.to_dict() for char, lock in self.locks.items()}
        return obj

    def _recipe(self) -> dict:
        return {
            "family": self.family,
            "preset": self.preset,
            "design": dict(self.design),
            "overrides": [dict(edit) for edit in self.overrides],
        }

    def apply(self, operations: list[Operation]) -> "Document":
        """Build a candidate. A bad operation anywhere rejects the entire batch."""
        if not isinstance(operations, list) or not operations:
            raise ValueError("Expected a nonempty list of operations")
        result = self._recipe()
        locks = dict(self.locks)
        layers = list(self.decorations)
        for op in operations:
            if not isinstance(op, dict):
                raise ValueError("Expected an operation object")
            if op.get("op") == "set" and op.keys() == {"op", "key", "value"}:
                key, value = op["key"], op["value"]
                _parameter(key, value)
                target = result if key in ("family", "preset") else result["design"]
                target[key] = value
            elif op.get("op") == "glyph" and op.keys() == {"op", "glyph", "action", "value"}:
                result["overrides"].append({
                    "glyph": op["glyph"], "op": op["action"], "value": op["value"],
                })
            elif op.get("op") in ("decorate", "clear"):
                layers = decoration.revise(layers, op)
            elif op.get("op") == "drawing" and op.keys() == {"op", "glyph", "drawing"}:
                char = op["glyph"]
                check_letter(char)
                if op["drawing"] is None:
                    locks.pop(char, None)
                else:
                    locks[char] = LockedDrawing(char, len(result["overrides"]), op["drawing"])
            else:
                raise ValueError("Malformed or unsupported operation")
        return Document(result["family"], result["preset"], result["design"],
                        tuple(result["overrides"]), locks, tuple(layers))


class StaleRevision(ValueError):
    """An edit or asynchronous build targeted an outdated document."""


class History:
    """Undo and redo create new revisions, so old build results never become current."""

    def __init__(self, document: Document):
        if not isinstance(document, Document):
            raise TypeError("History requires a validated Document")
        self._versions = [document]
        self._undo: list[Document] = []
        self._redo: list[Document] = []
        self._events: list[dict] = []
        self._prompts: dict[int, str] = {}
        self._lock = Lock()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def peek_undo(self) -> Document:
        with self._lock:
            if not self._undo:
                raise ValueError("Nothing to undo")
            return self._undo[-1]

    def peek_redo(self) -> Document:
        with self._lock:
            if not self._redo:
                raise ValueError("Nothing to redo")
            return self._redo[-1]

    def snapshot(self, *, include_chat: bool = False) -> dict:
        """Return one consistent copy of the replay log and its initial document."""
        with self._lock:
            result = {
                "initial": self.at(0).to_dict(),
                "revision": self.revision,
                "events": deepcopy(self._events),
            }
            if include_chat:
                result["chat"] = [
                    {"revision": rev, "prompt": text} for rev, text in self._prompts.items()
                ]
            return result

    @property
    def current(self) -> Document:
        return self._versions[-1]

    @property
    def revision(self) -> int:
        return len(self._versions) - 1

    def at(self, revision: int) -> Document:
        if type(revision) is not int or not 0 <= revision <= self.revision:
            raise ValueError("Unknown revision")
        return self._versions[revision]

    def _check(self, expected: int) -> None:
        if type(expected) is not int or expected != self.revision:
            raise StaleRevision(
                f"Expected revision {expected}, current revision is {self.revision}"
            )

    def _append(self, candidate: Document, event: dict) -> Document:
        if candidate != self.current:
            self._undo.append(self.current)
            self._redo.clear()
            self._versions.append(candidate)
            self._events.append(event)
        return self.current

    def reset(self, *, expected_revision: int) -> Document:
        """Start again from the studio defaults, retaining an undo point."""
        with self._lock:
            self._check(expected_revision)
            return self._append(Document("Orbit"), {"action": "reset"})

    def restore(self, revision: int, *, expected_revision: int) -> Document:
        """Make an earlier snapshot current while retaining the existing history."""
        with self._lock:
            self._check(expected_revision)
            return self._append(self.at(revision), {"action": "restore", "revision": revision})

    def apply(
        self, operations: list[Operation], *, expected_revision: int, prompt: str | None = None
    ) -> Document:
        with self._lock:
            self._check(expected_revision)
            if prompt is not None and (not isinstance(prompt, str) or len(prompt) > 500):
                raise ValueError("Invalid prompt")
            batch = deepcopy(operations)
            candidate = self.current.apply(batch)
            self._append(candidate, {"action": "apply", "operations": batch})
            if prompt is not None and self.revision != expected_revision:
                self._prompts[self.revision] = prompt
            return self.current

    def _move(self, expected: int, source: list[Document], dest: list[Document]) -> Document:
        with self._lock:
            self._check(expected)
            if not source:
                raise ValueError("No revision in that direction")
            dest.append(self.current)
            self._versions.append(source.pop())
            self._events.append({"action": "undo" if source is self._undo else "redo"})
            return self.current

    def undo(self, *, expected_revision: int) -> Document:
        return self._move(expected_revision, self._undo, self._redo)

    def redo(self, *, expected_revision: int) -> Document:
        return self._move(expected_revision, self._redo, self._undo)
