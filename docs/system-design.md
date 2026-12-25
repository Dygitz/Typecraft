# Typecraft system design

**Target** · A local desktop studio with a browser development mode. See the [roadmap](roadmap.md) for implementation status.

A designer describes a font, changes one letter, adjusts the family, then downloads the result. The project owns the design. The chat transcript explains it, and each compiled font represents a particular revision. Editing, preview and export work without a Typecraft account, hosted database or subscription.

## Runtime

```mermaid
flowchart TD
    Chat["Prompt panel"] --> UI["React studio"]
    Canvas["Glyph editor and controls"] --> UI
    UI --> Bridge["Tauri commands or local development bridge"]
    Bridge --> Worker["Python worker"]
    Worker --> Plan["Offline parser or optional model"]
    Plan --> Ops["Validated operations"]
    Worker --> Ops
    Ops --> Doc["Candidate document"]
    Doc --> Build["Build and validate"]
    Build --> Commit["Revision check and commit"]
    Commit --> Project["Local project file"]
    Commit --> Proof["Preview and export"]
```

| Boundary | Responsibility |
| --- | --- |
| React, TypeScript, Vite | Chat, selection, sample text, visual comparisons and design controls. Load validated bytes with the browser FontFace API. |
| Tauri | Native dialogs, scoped file access, OS credential storage and worker lifecycle. Bundle the Python interpreter, native dependencies and pinned engine code. |
| Python 3.12 | Own the authoritative document, history, planning and compilation. Run CPU-intensive jobs away from the UI thread. |
| External models | Optional tools for translating less constrained requests into the same operations. Use an explicitly selected local or cloud provider. |

In development the browser can use a loopback-only adapter with an ephemeral token and an origin allowlist. The packaged app uses a supervised sidecar over framed standard input and output. Both transports use the same versioned messages. Keep logs on stderr and send request IDs, project ID and expected revision with every mutation. Use opaque artifact handles for previews and native dialogs for file destinations.

## Document and operations

The first target is one Regular face. The initial public interchange shape is deliberately small.

```json
{
  "family": "Orbit",
  "preset": "geometric",
  "design": {"width": 1.15, "stem": 88.2},
  "overrides": [{"glyph": "R", "op": "slant", "value": 12}]
}
```

Preset values supply defaults. Explicit design values take precedence. The document records ordered overrides by letter. Later versions will add stable glyph names, master identity, component relationships, custom outlines, axes and kerning overrides. Never use transient IDs created by a UFO import as persistent keys.

A request such as “Tilt the R by 12 degrees” produces a batch.

```json
[{"op":"glyph","glyph":"R","action":"slant","value":12}]
```

“Make it 15% wider” reads the current effective width and proposes an absolute set operation. For a starting width of 1.0 this gives the following batch.

```json
[{"op":"set","key":"width","value":1.15}]
```

Relative operations resolve against the requested revision once. Retrying must never multiply the width twice. A model may propose only the supported operations. An unclear request leaves the project unchanged. Manual controls, offline English commands and future model responses all pass through the same validator.

## A successful turn

1. Capture the revision, selection and effective design. Record the request ID for deduplication.
2. Plan a bounded operation batch and build an immutable candidate. Reject malformed fields, unsupported parameters and out-of-range values atomically.
3. Generate sources in a fresh working directory, replay compatible overrides, compile and validate the candidate. Keep the last good proof visible.
4. Commit only if the captured revision is still current. A newer edit, undo or redo invalidates older builds. Discard stale results and offer a retry on the new snapshot.
5. Cache each artifact by document content, engine versions, format and build options. Return the bytes for the chosen revision. Export the same bytes for the previewed format. Validate other formats from that exact snapshot.

Undo and redo move through immutable snapshots with increasing revision tokens. A new edit after undo clears the redo path. Past snapshots remain available for comparison or export. Cancellations, failed builds and rejected proposals never replace the last good document.

## Font engine boundary

```mermaid
flowchart TD
    Spec["Allowlisted design specification"] --> PC["Punchcutter"]
    PC --> UFO["UFO sources and Designspace"]
    UFO --> Adapter["Normalize kerning group identifiers"]
    Adapter --> FC["Fontcel import"]
    FC --> Edits["Replay glyph edits"]
    Edits --> Compile["Compile TTF or WOFF2"]
    Compile --> QA["Validate binary and shaping"]
```

Use the [pinned upstream sources](../THIRD_PARTY.md) through narrow adapters. Generate native specifications from permitted fields only. Do not accept file paths, custom Python glyph scripts or remote imports from model output or project files. Keep application telemetry off.

- **Punchcutter** constructs outlines and initial spacing, kerning and features. Request source output with an empty list of binary formats to avoid compiling twice.
- **Adapter** maps dotted kerning group suffixes such as `a.ss01` to collision-free identifiers and updates both pair sides. Preserve the underlying glyph names. For future multi-master imports preserve explicit zero-length control handles and test corresponding contours.
- **Fontcel** imports the editable sources, resolves glyph identities, applies edits and compiles the result. Check coverage, shaping, layout tables and OpenType Sanitizer results before export.
- **Preview** renders actual font bytes. A variable axis may update instantly in the UI if the font exposes it. Changes to the underlying drawings require a validated rebuild. Never substitute CSS effects for exported geometry.

The editor targets Latin designs within Punchcutter's eight presets. [Variable export](variable.md) creates Regular and Bold masters, validates compatibility and replays relative edits on each master. Static OTF uses CFF outlines. Manual drawings currently have a Regular master only, so variable builds report locked letters without changing them.

## Preserving manual edits

| Glyph mode | On regeneration |
| --- | --- |
| Generated | Accept the newly generated drawing. |
| Relative | Resolve the glyph in the new source and replay typed edits in order. |
| Locked | Keep the saved outline and warn about metric or weight mismatches. |
| Custom | Keep the independent drawing or construction data and validate its references. |

The editor supports generated, relative and locked modes. A new double-storey a can have a different number of contours or points. Never transfer a manual point edit by index alone. Preserve the old drawing, show the candidate alongside it and let the designer resolve the conflict. Include accented composites and all affected masters in validation.

## Storage and privacy

A portable `.typecraft` archive and its unpacked equivalent share a versioned manifest. Store the active revision, design, operations, engine pins, editable sources and override drawings. Keep optional conversation records separate from optional cached previews. A user can omit the transcript when sharing a project. Write to a temporary file and atomically replace the destination after verification. Limit archive size, reject paths escaping the working directory and fail safely on unknown schema versions.

No database or remote backend is required. Offline commands and manual editing require no model. A future provider adapter can target a local OpenAI-compatible service or an explicitly configured cloud endpoint. Show the outgoing context before enabling remote use. Keep provider keys in the OS credential store and out of files, logs and exports.

## Release checks

- Start offline, create Orbit, tilt the R, widen the family and check the tilt survives.
- Undo, redo, save, reopen, export and compare the font with the selected revision.
- Reject an invalid batch and race a slow generation against a newer revision.
- Compare character coverage, advances and representative shaped strings with the source. Test accents, alternates and kerning pairs.
- Test clean-machine installation on macOS, Windows and Linux without a separate Python installation. Include all applicable licenses before distributing bundles.
