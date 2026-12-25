# Checking a generated TrueType export

A complete generated font must cover all **95 printable ASCII characters** from space through tilde. This includes uppercase, lowercase, digits, punctuation and symbols. A proof can omit characters by design. Neither mode fills gaps from a preset.

## Export a project

After [developer setup](compiler.md#developer-setup), use the [revision CLI](revise.md) with a saved version 4 project. Use a fresh destination for each export.

```sh
python -m typecraft.revise export Orbit.typecraft orbit-complete
python -m typecraft.revise export Study.typecraft study-subset --proof
```

The first command requires complete ASCII coverage. The second permits a subset. Both compare the compiled character map to the source drawings and implicit space. Typecraft checks the exact TTF bytes before creating the export folder. Errors stop export. Warnings allow it. A successful export includes `proof.ttf` and `quality.json` alongside the editable source. The project archive and any previous export stay unchanged.

Initial samples and intermediate [expansion](expand.md) directories are working proofs. Inspect those files independently or open their source in a generated project to request a complete export.

## Check a file offline

```sh
python -m typecraft.quality orbit-complete/proof.ttf
python -m typecraft.quality study-subset/proof.ttf --proof --expected HOno
```

The checker writes a JSON report to standard output and exits with a nonzero status on errors. It never calls a provider or rewrites the file. Use `--expected` to supply the exact characters you drew. Without this option, the standalone checker has no project to compare against. It still enforces printable ASCII coverage unless you explicitly select `--proof`.

## Interpret the report

- `complete` records whether full coverage was requested. `covered` lists mapped characters, including space. `missing` lists the printable ASCII characters absent from the map. If the map cannot be read, the report starts with no verified coverage.
- `errors` and `warnings` contain a stable `code`, a suggested action in `message` and affected characters in `glyphs`. An empty string indicates a file-wide issue. Address the first error and check again. A failed structural check can prevent later measurements.
- `kerning` records observed nonzero pair adjustments in font units. For example, a value of −25 for `AV` means shaping that pair reduced the advance of A by 25 units. Compare these values with your approved adjustments.

| Check | What to do |
| --- | --- |
| Sanitizer, checksums or unreadable tables | Verify OpenType Sanitizer is installed. Rebuild the file from the saved project. |
| Coverage or Unicode maps | Finish the missing drawings or choose an intentional proof. Check that every code point maps consistently to its own generated glyph. |
| Outlines and metrics | Repair blank or invalid contours, clipped ink, incorrect bounds, bearings or nonpositive advances. Space must remain blank. |
| Shaping and spacing | Inspect substitutions, invalid advances or positioning outside the supported horizontal pair adjustment range of ±100 units. |
| Overhang or collision warnings | Review the listed letters and pairs in a [rendered specimen](specimen.md). Intentional overlaps can be appropriate in a display face. |

The engine checks individual glyphs and shapes all pairs of covered non-space printable ASCII characters with HarfBuzz. It tests shared ink at 96 pixels per em for repeated letters, adjusted pairs and a sample of difficult combinations including `AV`, `To`, `nn`, `OO` and punctuation. A clean result cannot establish visual quality, language support or legibility at every size.

## Scope

This check targets Typecraft's generated [static Regular TTF](vector.md) with a 1,000-unit em, compiler-assigned glyph names and at most 256 source drawings. It accepts files up to 8 MiB. Preset projects retain their [separate compiler checks](compiler.md) for TTF, OTF, WOFF2 and variable exports. Generating a variable family would require compatible outlines and metrics across multiple masters. A single generated drawing per character provides no weight axis.

In Python, use `report = inspect_font(data, expected="".join(source["glyphs"]), complete=True)` and `require_export(report)` from `typecraft.quality` before publishing the bytes. The existing Python helper `revise.export(history, folder)` continues to write proofs for compatibility. Pass `complete=True` to require full ASCII there.
