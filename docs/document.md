# Editing a font document

A `Document` is an immutable recipe for a font. Its design stores explicit
settings only. Switching presets preserves those settings and all character
edits. The generator supplies defaults for unspecified properties.

## Example

Run Python 3.12 with `PYTHONPATH=engine` from the repository root.

```python
import json
from typecraft.document import Document, History

history = History(Document("Orbit"))
revision = history.revision
base = history.at(revision)
edits = [
    {"op": "set", "key": "width", "value": 1.1},
    {"op": "glyph", "glyph": "R", "action": "slant", "value": 12},
]
candidate = base.apply(edits)
# Render and validate candidate.to_dict() before committing.
saved = history.apply(edits, expected_revision=revision)
assert saved == candidate
assert history.undo(expected_revision=1) == base
assert history.redo(expected_revision=2) == saved

data = json.dumps(history.at(1).to_dict())
assert Document.from_dict(json.loads(data)) == saved
```

An invalid operation anywhere in the batch raises `ValueError` without changing
the document or history. Each change, including undo and redo, gets a fresh
revision number. Repeating the same settings leaves the revision unchanged.
If another edit finishes first, `StaleRevision` rejects the outdated write.
Discard its preview and replan against the latest snapshot.

A new edit after undo clears redo. Earlier snapshots remain available through
`history.at(revision)` for export. History lives in memory. The JSON example
saves a single recipe, excluding undo history, generated files and credentials.

## JSON contract

The top-level fields are `family`, `preset`, `design` and `overrides`. Only
`family` is required on load. The others default to `"geometric"`, `{}` and
`[]`. Use `to_dict()` for a detached JSON-compatible copy.

The `set` operation replaces one field. Its key is either `family`, `preset` or
the name of a design property.

| Key | Allowed values |
| --- | --- |
| family | 1–48 ASCII letters, digits, spaces or hyphens. Start with a letter or digit and omit trailing spaces. |
| preset | geometric, grotesque, humanist, rounded, slab, technical, condensed, contrast |
| stem | 40–130 |
| width | 0.7–1.3 |
| soften | 0–0.32 |
| spacing | 0.7–1.4 |
| roundness | 0.5–0.78 |
| contrast | 0–0.55 |
| slant | 0–15 degrees |
| a | single or double |

Each `glyph` operation appends one relative edit to `overrides`. The example
above stores `{"glyph":"R","op":"slant","value":12}`. Resolve letters by
case-sensitive character on each build because generated outline IDs can change.
Apply overrides in order, up to 256 per document. Supported targets are A–Z
and a–z. The actions are `slant` (−30 to 30 degrees) and `advance` (−200 to
200 font units). Bounds apply per edit. Compilation still needs to check that
the combined edits produce a usable font.

A document can also store [decorations](decorations.md). The `decorate` and `clear` operations affect generated outlines. Manual locks retain priority.
