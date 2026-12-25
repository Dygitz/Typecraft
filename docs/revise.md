# Revising original lettering

Start with the [developer setup](compiler.md#developer-setup) and a [proof](proof.md) containing `HOno`. You can also start from an [expanded font](expand.md) directory. The commands below run from the repository root. They take new file and directory names for `new` and `export`. Other commands update the project in place.

```sh
python -m typecraft.revise new my-proof Orbit.typecraft
python -m typecraft.revise lock Orbit.typecraft HO
python -m typecraft.revise edit Orbit.typecraft no \
  --prompt "Keep the capitals and soften the lowercase" \
  --kind local --endpoint http://127.0.0.1:11434/v1/chat/completions \
  --model your-model
python -m typecraft.revise undo Orbit.typecraft
python -m typecraft.revise redo Orbit.typecraft
python -m typecraft.revise export Orbit.typecraft orbit-review --proof
```

Use `unlock` with the same arguments as `lock` to release a drawing. Each lock change, edit, undo and redo advances the revision number. Undo followed by a new edit starts a new branch and clears redo. If an operation fails, the old project remains usable.

## What the model sees

Only `edit` contacts a [provider](providers.md). It sends the prompt, validated design brief, the selected characters and their current paths and advances, plus fixed instructions and the model name. It makes one model call with at most one retry. Cloud requests require a key saved for the exact URL. Providers may retain data or charge for attempts. A loopback service may forward requests.

Select one to eight distinct, unlocked characters per edit. A follow-up uses the **latest drawings**. Typecraft leaves every unselected drawing and the shared brief intact. It rejects missing or extra glyphs, invalid outlines, failed font checks and replies to stale revisions. The next request carries no chat transcript. Add `--include-prompts` to **each** modifying command to retain successful prompts. Saving without it removes prior prompts too. The design brief can echo the original prompt. Avoid sensitive content in prompts, project names and shell history.

## Bring reviewed changes back

Export checks [the final TTF](quality.md) for the entire printable ASCII set by default. Use `--proof` to export a deliberate subset. It prints the revision number and writes `source.json`, `brief.json`, `locks.json`, `quality.json` and `proof.ttf` in a new directory. A lock file is a JSON array of distinct single-character strings in the font. Proofs without a lock file start unlocked.

Use the exported directory as the input for [visual review](review.md). Choose a fresh output directory such as `corrections`. Inspect the proposed rendering and approve the exact changed letters. For example, if the review changed only `o` in an export of revision 4, run the following command.

```sh
python -m typecraft.revise apply Orbit.typecraft corrections/accepted o --revision 4
```

Use the number printed when the reviewed source was exported. Typecraft checks the revision, family, brief, character coverage and locks. A changed locked glyph or any difference outside the approved letters rejects the whole batch. The approved replacement is one undoable revision. The compiler rebuilds the font from source locally, ignoring external font binaries and review transcripts.

## Format and compatibility

Generated projects use version 4 of the [portable archive](projects.md), with the same single manifest, 2 MiB limits and 1,024-event limit. The manifest stores the original vector source, brief with shared metrics, initial locks, engine pins, revision number and ordered changes. Each change stores a replacement lock list, complete drawings for edited or newly added characters or an undo or redo action. Provider settings, keys, raw responses and generated binaries stay out of the archive.

Open with `project.load(path, allow_generated=True)` in Python. This returns `VectorHistory` for version 4 and the existing `History` for versions 1 through 3. The [desktop studio](original-studio.md) opens both formats. The ordinary interactive CLI supports only preset projects. Use the revision CLI for generated projects. Reopening a generated project requires local engine dependencies and no model access.

A new archive is published using a hard link on the destination filesystem. Subsequent CLI writes compare the file with the original before atomic replacement. A short-lived sibling `.typecraft.lock` prevents two CLI writers from committing at once. If a process crashes during a save, check that all writers have exited before removing a leftover lock.
