# Roadmap

Typecraft's next goal is to turn an ordinary creative prompt into original, editable lettering. For example, start with “hand-painted signs for a haunted carnival”, review a few letters, then ask “keep the capitals and soften the lowercase”. Save the project, reopen it offline and export the same design.

The [desktop studio](../README.md#local-studio) already edits a preset, applies custom [decorations](decorations.md) and exports fonts. Generating a new alphabet from scratch is a separate development track. Each linked issue records its current status. A working engine API can land before the desktop interface.

## From a prompt to a proof

Start with a small set of letters that exposes the design's straight strokes, curves, counters and spacing. A proof font should always identify its character coverage.

| Work | How to check it |
| --- | --- |
| [#29 Design brief](https://github.com/Dygitz/Typecraft/issues/29) | A mood or use case yields shared measurements, visual guidance and constraints without choosing a preset. |
| [#30 Vector compiler](https://github.com/Dygitz/Typecraft/issues/30) | Draw original contours, including curves and holes, and reopen the sanitized TrueType file. |
| [#31 Specimen and diagnostics](https://github.com/Dygitz/Typecraft/issues/31) | Render compiled bytes locally and locate missing, blank, overlapping or clipped letters in a sample. |
| [#32 Prompt-to-proof workflow](https://github.com/Dygitz/Typecraft/issues/32) | Connect the three independent components. Inspect the brief, glyph source, TTF, PNG and report from one prompt. |

## From a proof to a typeface

After #32, alphabet expansion, visual review and project persistence can proceed independently.

| Work | How to check it |
| --- | --- |
| [#33 Character coverage and consistency](https://github.com/Dygitz/Typecraft/issues/33) | Expand approved letters to Latin upper and lowercase, digits and common punctuation. Resume an interrupted batch without redrawing approved letters. |
| [#34 Spacing and kerning](https://github.com/Dygitz/Typecraft/issues/34) | Shape real words and difficult pairs from #33, compare spacing and preserve locked values. |
| [#35 Optional visual feedback](https://github.com/Dygitz/Typecraft/issues/35) | Review a rendered specimen, propose targeted fixes, rerender and reject regressions. Text-only providers retain local checks. |
| [#36 Conversation and projects](https://github.com/Dygitz/Typecraft/issues/36) | Refine one part of an existing design, undo the change and reopen the project with locks intact. |

## Desktop and release checks

| Work | How to check it |
| --- | --- |
| [#37 Desktop workflow](https://github.com/Dygitz/Typecraft/issues/37) | Connect #32 and #36 to the bundled worker. Preview, accept, refine and export a proof without developer tools. |
| [#38 Export validation](https://github.com/Dygitz/Typecraft/issues/38) | Check actual exported bytes after #33 and #34. Distinguish incomplete coverage and broken files from aesthetic warnings. |
| [#39 Prompt evaluation](https://github.com/Dygitz/Typecraft/issues/39) | Evaluate diverse prompts and revisions across #35, #37 and #38. Publish rendered examples, request counts, limitations and failures. |

Keep ordinary editing local. Model calls require an explicit provider choice, a clear description of what leaves the computer and a bounded request budget. No hosted Typecraft service or account is required. Test using fixtures in CI. Live provider checks are opt-in. Human review remains essential for legibility and style.

## Existing foundations

| Milestone | Work | Exit check |
| --- | --- | --- |
| Offline foundations | [#1 Document](https://github.com/Dygitz/Typecraft/issues/1) · [#2 Compiler](https://github.com/Dygitz/Typecraft/issues/2) · [#3 Prompts](https://github.com/Dygitz/Typecraft/issues/3) | Three independent components agree on one JSON document. |
| First usable loop | [#4 Local session](https://github.com/Dygitz/Typecraft/issues/4) · [#5 Project files](https://github.com/Dygitz/Typecraft/issues/5) | Revise a font, save it, reopen offline and export the same design. |
| Studio | [#6 Worker](https://github.com/Dygitz/Typecraft/issues/6) · [#7 React editor](https://github.com/Dygitz/Typecraft/issues/7) · [#8 Tauri](https://github.com/Dygitz/Typecraft/issues/8) | Open, edit, preview and export on a computer without developer tools. |
| Richer editing | [#9 Model providers](https://github.com/Dygitz/Typecraft/issues/9) · [#10 Glyph editing](https://github.com/Dygitz/Typecraft/issues/10) · [#11 Variable fonts](https://github.com/Dygitz/Typecraft/issues/11) | Select a letter, refine it, resolve conflicting edits and inspect multiple weights. |
| Distribution | [#12 Releases](https://github.com/Dygitz/Typecraft/issues/12) | Install from a release and complete the same offline workflow across supported platforms. |

See [release checks](releases.md) for the distinction between CI builds and published downloads, and [model providers](providers.md) for the current Groq configuration.
