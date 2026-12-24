# Roadmap

The issue tracker records current progress. Numbers below identify work items, not release dates. Each row ends with a user-visible check.

| Milestone | Work | Exit check |
| --- | --- | --- |
| Offline foundations | [#1 Document](https://github.com/Dygitz/Typecraft/issues/1) · [#2 Compiler](https://github.com/Dygitz/Typecraft/issues/2) · [#3 Prompts](https://github.com/Dygitz/Typecraft/issues/3) | Three independent components agree on one JSON document. |
| First usable loop | [#4 Local session](https://github.com/Dygitz/Typecraft/issues/4) · [#5 Project files](https://github.com/Dygitz/Typecraft/issues/5) | Revise a font, save it, reopen offline and export the same design. |
| Studio | [#6 Worker](https://github.com/Dygitz/Typecraft/issues/6) · [#7 React editor](https://github.com/Dygitz/Typecraft/issues/7) · [#8 Tauri](https://github.com/Dygitz/Typecraft/issues/8) | Open, edit, preview and export on a computer without developer tools. |
| Richer editing | [#9 Model providers](https://github.com/Dygitz/Typecraft/issues/9) · [#10 Glyph editing](https://github.com/Dygitz/Typecraft/issues/10) · [#11 Variable fonts](https://github.com/Dygitz/Typecraft/issues/11) | Select a letter, refine it, resolve conflicting edits and inspect multiple weights. |
| Distribution | [#12 Releases](https://github.com/Dygitz/Typecraft/issues/12) | Install from a release and complete the same offline workflow across supported platforms. |

The first three issues can proceed in parallel. Provider integrations are optional, and the offline workflow must keep working after they land.
