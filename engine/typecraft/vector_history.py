"""Revisioned, original vector sources. Keep provider traffic out of the log."""

from copy import deepcopy
from threading import Lock

from . import provider
from .director import validate_brief
from .document import StaleRevision
from .expand import COVERAGE
from .proof import _DRAW
from .vector import _outline, compile_vector

_EDIT = _DRAW + """
This is a follow-up. Refine the supplied 'current' drawings.
Preserve details and advances unless the prompt calls for a change. Return the
full replacement outline and advance for each requested character only."""

_MAX_TARGETS = 8


def _selection(chars, glyphs, *, limit=256):
    if (not isinstance(chars, list) or len(chars) > limit or
            any(not isinstance(c, str) or c not in glyphs for c in chars) or
            len(chars) != len(set(chars))):
        raise ValueError(f"Select up to {limit} distinct characters from the font.")


class VectorHistory:
    """Each state shares unchanged drawings. Public snapshots are detached."""

    def __init__(self, source: dict, brief: dict, locks: list[str] | None = None):
        self._mutex = Lock()
        self._brief = validate_brief(brief)
        source = deepcopy(source)
        compile_vector(source)
        if locks is None:
            locks = []
        _selection(locks, source["glyphs"])
        self._initial = self._state = (source, frozenset(locks))
        self._events = []
        self._undo = []
        self._redo = []

    @property
    def revision(self):
        return len(self._events)

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    @property
    def source(self):
        return deepcopy(self._state[0])

    @property
    def locks(self):
        return self._state[1]

    @property
    def brief(self):
        return deepcopy(self._brief)

    def current(self):
        """Take one consistent, detached snapshot for export or visual review."""
        with self._mutex:
            return self.source, self.brief, sorted(self.locks), self.revision

    def snapshot(self, *, include_chat=False):
        with self._mutex:
            initial, locks = self._initial
            events = deepcopy(self._events)
            if not include_chat:
                for event in events:
                    event.pop("prompt", None)
            return {"initial": deepcopy(initial), "locks": sorted(locks), "brief": self.brief,
                    "revision": self.revision, "events": events}

    def _check(self, expected):
        if type(expected) is not int or self.revision != expected:
            raise StaleRevision("The font changed. Review the latest revision and try again.")

    def _targets(self, chars):
        _selection(chars, self._state[0]["glyphs"], limit=_MAX_TARGETS)
        if not chars or self.locks.intersection(chars):
            raise ValueError("Select at least one glyph and exclude locked glyphs.")

    def _apply(self, event, *, replay=False):
        """Called with the mutex held or on a private instance during replay."""
        if not isinstance(event, dict):
            raise ValueError("Invalid vector event")
        source, locks = self._state
        glyphs = source["glyphs"]
        if event in ({"action": "undo"}, {"action": "redo"}):
            previous, following = self._undo, self._redo
            if event["action"] == "redo":
                previous, following = following, previous
            if not previous:
                raise ValueError("Nothing to " + event["action"])
            following.append(self._state)
            self._state = previous.pop()
        else:
            if event.keys() == {"locks"}:
                _selection(event["locks"], glyphs)
                candidate = (source, frozenset(event["locks"]))
            elif event.keys() == {"add"} or event.keys() - {"prompt"} == {"glyphs"}:
                if "prompt" in event:
                    prompt = event["prompt"]
                    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 500:
                        raise ValueError("Invalid saved prompt")
                edits = event.get("add", event.get("glyphs"))
                if not isinstance(edits, dict) or not edits:
                    raise ValueError("Expected nonempty glyph changes.")
                if "add" in event:
                    if not edits.keys() <= set(COVERAGE) - glyphs.keys() or len(glyphs) + len(edits) > 256:
                        raise ValueError("Expansion may only add new printable ASCII characters.")
                else:
                    self._targets(list(edits))
                updated = {**source, "glyphs": glyphs | edits}
                if replay:
                    # Validate every historical path, including discarded branches,
                    # without running an external sanitizer for every revision.
                    for item in edits.values():
                        if (not isinstance(item, dict) or item.keys() != {"advance", "path"}
                                or type(item["advance"]) is not int or not 1 <= item["advance"] <= 2000):
                            raise ValueError("Invalid saved glyph")
                        _outline(item["path"])
                candidate = (updated, locks)
            else:
                raise ValueError("Unknown vector event")
            if candidate == self._state:
                raise ValueError("The revision makes no changes.")
            self._undo.append(self._state)
            self._redo.clear()
            self._state = candidate
        self._events.append(event)

    @classmethod
    def replay(cls, obj):
        if obj.keys() != {"version", "engines", "initial", "brief", "locks", "revision", "events"}:
            raise ValueError("Unexpected vector project fields")
        if not isinstance(obj["locks"], list):
            raise ValueError("Expected an initial list of locks")
        history = cls(obj["initial"], obj["brief"], obj["locks"])
        for event in obj["events"]:
            history._apply(event, replay=True)
        return history

    def set_locks(self, chars: list[str], *, expected_revision: int):
        with self._mutex:
            self._check(expected_revision)
            self._apply({"locks": deepcopy(chars)})

    def undo(self, *, expected_revision: int):
        with self._mutex:
            self._check(expected_revision)
            self._apply({"action": "undo"})

    def redo(self, *, expected_revision: int):
        with self._mutex:
            self._check(expected_revision)
            self._apply({"action": "redo"})

    def extend(self, additions: dict, *, expected_revision: int):
        """Keep existing drawings and locks. One accepted expansion is one undo step."""
        if not isinstance(additions, dict):
            raise ValueError("Expected additional glyphs")
        with self._mutex:
            self._check(expected_revision)
            initial = self._state[0]
            additions = deepcopy(additions)
        compile_vector({**initial, "glyphs": initial["glyphs"] | additions})
        with self._mutex:
            self._check(expected_revision)
            self._apply({"add": additions})

    def apply(self, glyphs: dict, *, expected_revision: int, prompt: str | None = None,
              cancelled=lambda: False):
        """Replace only these unlocked glyphs. Validate the whole font before committing."""
        if not isinstance(glyphs, dict):
            raise ValueError("Expected glyph replacements")
        with self._mutex:
            self._check(expected_revision)
            self._targets(list(glyphs))
            source = self._state[0]
            replacements = deepcopy(glyphs)
        event = {"glyphs": replacements}
        if prompt is not None:
            event["prompt"] = prompt
        compile_vector({**source, "glyphs": source["glyphs"] | replacements})
        if cancelled():
            raise provider.ProviderError("Request cancelled.")
        with self._mutex:
            self._check(expected_revision)
            self._apply(event)

    def edit(self, letters: str, prompt: str, config: dict, *, expected_revision: int,
             cancelled=lambda: False):
        if not isinstance(letters, str):
            raise ValueError("Choose characters to edit.")
        with self._mutex:
            self._check(expected_revision)
            self._targets(list(letters))
            source = self._state[0]["glyphs"]
            context = {"letters": letters, "prompt": prompt, "brief": self.brief,
                       "current": {char: deepcopy(source[char]) for char in letters}}
        # Never hold the history lock across a provider request.
        response = provider._complete(config, _EDIT, context, cancelled=cancelled)
        if cancelled():
            raise provider.ProviderError("Request cancelled.")
        if (response.keys() != {"glyphs"} or not isinstance(response["glyphs"], dict)
                or response["glyphs"].keys() != set(letters)):
            raise provider.ProviderError("The reply must contain exactly the selected glyphs.")
        self.apply(response["glyphs"], prompt=prompt, expected_revision=expected_revision,
                   cancelled=cancelled)
