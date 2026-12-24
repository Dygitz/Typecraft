"""Immutable font recipes and an in-memory, optimistic revision history."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from threading import Lock
from types import MappingProxyType
from typing import Literal, TypedDict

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


Operation = SetParameter | EditGlyph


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
        object.__setattr__(self, "design", MappingProxyType(design))
        object.__setattr__(self, "overrides", tuple(map(_override, self.overrides)))

    @classmethod
    def from_dict(cls, obj: dict) -> "Document":
        if (
            not isinstance(obj, dict)
            or "family" not in obj
            or obj.keys() - {"family", "preset", "design", "overrides"}
        ):
            raise ValueError("Invalid document fields")
        overrides = obj.get("overrides", [])
        if not isinstance(overrides, list):
            raise ValueError("Expected an array of overrides")
        return cls(
            obj["family"], obj.get("preset", "geometric"),
            obj.get("design", {}), tuple(overrides),
        )

    def to_dict(self) -> dict:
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
        result = self.to_dict()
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
            else:
                raise ValueError("Malformed or unsupported operation")
        return Document.from_dict(result)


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
        self._lock = Lock()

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

    def apply(self, operations: list[Operation], *, expected_revision: int) -> Document:
        with self._lock:
            self._check(expected_revision)
            candidate = self.current.apply(operations)
            if candidate != self.current:
                self._undo.append(self.current)
                self._redo.clear()
                self._versions.append(candidate)
            return self.current

    def _move(self, expected: int, source: list[Document], dest: list[Document]) -> Document:
        with self._lock:
            self._check(expected)
            if not source:
                raise ValueError("No revision in that direction")
            dest.append(self.current)
            self._versions.append(source.pop())
            return self.current

    def undo(self, *, expected_revision: int) -> Document:
        return self._move(expected_revision, self._undo, self._redo)

    def redo(self, *, expected_revision: int) -> Document:
        return self._move(expected_revision, self._redo, self._undo)
