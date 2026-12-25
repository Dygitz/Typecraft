# Local font worker

After [setting up the compiler](compiler.md#developer-setup), run `python -m typecraft.worker` with pipes for standard input and output. There is no server to configure. The initial design is Orbit, geometric, at revision 0. Each process owns one in-memory project.

## Protocol v1

Send one UTF-8 JSON object per line (maximum 8 MiB including the newline). Use one unique string `id` per request, a consistent string `projectId` for the session and an integer `expectedRevision`. IDs are limited to 128 characters. The first request binds the project ID. The worker remembers the last 1,024 request IDs and rejects duplicates. Use a fresh ID after a timeout and check the current state before retrying a change.

```json
{"id":"a","projectId":"studio","method":"prompt","expectedRevision":0,"prompt":"Tilt R by 12 degrees"}
```

Read stdout continuously. Each message echoes `id` and `projectId`. Builds send a `progress` event with `stage` set to `compiling`. Wait for one terminal event for that ID.

- `result` includes `revision`, `document`, `canUndo`, `canRedo` and `history` (an array of revision numbers and labels). A no-op keeps the current revision.
- `error` includes `code`, a readable `message` and the current `revision`. Malformed frames receive `INVALID_REQUEST` and empty IDs if the IDs cannot be read. A stale request gets `STALE_REVISION`. A failed build gets `BUILD_FAILED`. None changes the current document.

| Method | Additional input | Outcome |
| --- | --- | --- |
| `state` | None | Read the current revision without compiling, even with an old revision token. |
| `prompt` | `prompt` string | Apply [offline instructions](prompts.md) and return the new preview. |
| `undo`, `redo`, `reset` | None | Preview the candidate, then move through history or reset to Orbit. Reset can be undone. |
| `restore` | `revision` integer | Restore an earlier snapshot as a new revision. |
| `export` | `format` of `ttf` (default), `otf`, `woff2`, `vttf` or `vwoff2` | Return the selected revision's compiled bytes. A cached TTF is identical to its preview. |
| `save` | Optional boolean `includeChat` | Return `project`, a base64 .typecraft archive. Prompts are omitted by default. |
| `drawing` | `glyph` and `drawing` | Save a [locked outline](glyphs.md) from a TTF result’s `glyphs` map. Only explicit null unlocks it. |
| `model` | `prompt` and `provider` | Opt in to [model planning](providers.md) for this edit only. Validate and compile the result before committing. |
| `credential` | `provider` and `secret` | Store or delete an OS keychain entry. An empty secret deletes the entry. Never record request frames. |
| `open` | `project` base64 string | Validate the archive and compile its proof before replacing the history. The revision becomes the archive's saved revision. |
| `cancel` | `targetId` string | Cancel the pending job by ID. The target receives `CANCELLED`. |
| `shutdown` | None | Cancel outstanding work, acknowledge, finish any native call and exit. |

A preview or export returns `font` as base64 and `format` as a lowercase string. Previews use TTF. Pass decoded data to the host's save dialog or FontFace API. Only the dedicated credential request carries a key. Keep file paths outside the protocol.

## Export validation

A successful build includes `validation` with the requested `format`, the number of `checks` and an array of `warnings`. Each format has a separate report. Reusing the cached TTF also returns its original report. A failed variable build identifies incompatible drawings and leaves the current Regular proof, project and undo history intact. See the [format checks](variable.md).

Variable files use ordinary `.ttf` and `.woff2` extensions. To request a variable TTF from the worker, send

```json
{"id":"b","projectId":"studio","method":"export","expectedRevision":1,"format":"vttf"}
```

In the interactive CLI use `/export Orbit.otf`, `/export-variable Orbit-Variable.ttf` or `/export-variable Orbit-Variable.woff2`. For batch output use `python -m typecraft -p "Use geometric" --variable -o Orbit-Variable.ttf`. Variable OTF is unsupported.

## Concurrency and recovery

Only the current job may commit. The input loop checks the revision before starting a job and the worker checks it again before publishing the result. A valid newer edit supersedes the previous build and sends the old ID a cancellation error. Cancellation is logical. Any running native compilation finishes in the background and its output is discarded. A single compiler thread limits resource use. A second export that needs compilation receives `BUSY` while that thread has a pending job.

Clients should await a successful open before sending changes, discard obsolete request IDs and replace the whole local timeline after opening a file. State, cancel and shutdown accept any nonnegative revision. Closing stdin drains the last pending job for batch use. Restarting the process creates a fresh session. Send `open` with saved project bytes to recover a project.

Python hosts can use `Worker.submit(request, emit)` and `Worker.close()` directly. The callback can run on either thread under the session lock. Use a short, non-reentrant callback such as `queue.put`.
