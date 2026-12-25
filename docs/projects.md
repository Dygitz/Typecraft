# Portable projects

## Original lettering projects (version 4)

Open a generated `.typecraft` file in the desktop studio or the [revision CLI](revise.md). Both rebuild the preview from the original source locally. No model connection is needed to reopen, undo, change locks or export a TTF. A proof can contain only a few letters plus space. The [worker](worker.md#original-lettering) checks the actual exported coverage before allowing a complete font download.

The archive stores the design brief, initial outlines, locks and revision history. Each accepted expansion adds one `add` event mapping new characters to their paths and advances. Existing drawings and locks stay fixed. Older builds may reject projects with expansion events. Keep an earlier copy for compatibility. Desktop saves omit prompt history, but the brief may contain wording from the prompt. Review it before sharing.

## Preset projects

Use one session to save a design, experiment and recover an earlier snapshot.

```text
Create a geometric font called Orbit
Tilt the R by 12 degrees
/save Orbit.typecraft
Make it wider
/open Orbit.typecraft
/restore 1
/undo
/export Orbit.ttf
```

Save before opening a project. A successful open replaces the active session, including its undo and redo stacks. A failed open leaves it intact. Use `/show` to see the current revision. Revision 0 is the starting document. Restoring an earlier snapshot creates an undoable change whenever the design differs.

- `/save Orbit.typecraft` writes a portable archive. To update a saved project, save to its filename again.
- `/save-dir Orbit` writes an unpacked project to the directory `Orbit`. Use `/open Orbit` to reopen it. This form works well with Git.
- `/save-chat Orbit.typecraft` includes successful offline prompts that changed the document. Save normally to omit prompts when sharing. Edits, family names and historical design choices remain in both forms. Do not enter secrets as design content.
- `/export Orbit.ttf`, `/export Orbit.otf` or `/export Orbit.woff2` builds an installable or web font. See [variable export](variable.md) for an adjustable weight axis. The project stores editable instructions. A font export contains the resolved design.

## Format version 3

Version 3 stores [decorative outline recipes](decorations.md) in the initial document and edit history. Typecraft still reads version 1 projects and version 2 [locked drawings](glyphs.md). Saving writes version 3. Keep an older copy if you also use an earlier build.

The archive contains a single UTF-8 file, `manifest.json`. The directory form uses the same file. Keeping the entire log together allows one atomic replacement even when updating an unpacked project. Temporary files live beside the destination. Invalid or unsupported existing projects cannot be overwritten by a save.

| Field | Meaning |
| --- | --- |
| `version` | Integer schema version. Unsupported versions are rejected. |
| `engines` | Fixed Punchcutter and Fontcel revisions from the [engine setup](compiler.md). The reader checks compatibility locally. |
| `initial` | Validated [design document](document.md) at revision 0. |
| `revision` | Current revision number, equal to the number of committed events. |
| `events` | Ordered apply batches, undo, redo, reset and restore actions. Restore references an earlier revision. |
| `chat` | Optional list of revision and prompt pairs. The offline parser verifies each prompt against its corresponding edit. |

The reader validates each event and replays it against the prior document. Reopening requires no model, remote service, font compiler or original file paths. Normal compiler dependencies are still needed to generate new font files. The manifest contains neither provider configuration nor operating system credentials.

Both the input archive and its unpacked manifest have a 2 MiB limit. Projects support up to 1,024 committed revisions. The reader accepts only the exact manifest entry and never extracts files. New scripts, custom source paths and arbitrary metadata cannot be supplied as project fields.

## Python API

```python
from pathlib import Path
from typecraft import project
from typecraft.document import Document, History

history = History(Document("Orbit"))
history.apply([{"op": "set", "key": "width", "value": 1.15}], expected_revision=0)
project.save(Path("Orbit.typecraft"), history)
reopened = project.load(Path("Orbit.typecraft"))
assert project.loads(project.dumps(reopened)).current == history.current
```
