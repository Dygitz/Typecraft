# Spacing and kerning for generated type

Use this offline command to inspect words from an [original proof](proof.md) or an [expanded alphabet](expand.md). An advance sets the distance to the next character. A kerning pair changes that distance only when two particular characters meet. Both are measured in font units, with 1,000 units per em.

## Compare a sample

After [developer setup](compiler.md#developer-setup), choose a sample of 2–64 printable ASCII characters present in the input. Include at least one adjacent pair. Spaces separate the test groups. For a proof containing only `H`, `O`, `n` and `o`, try `HO OO nn no`. For a complete alphabet, try this example.

```sh
python -m typecraft.spacing --proof complete --output spacing-review \
  --sample "AV To nn OO o., Tonic AVATAR"
```

Compare `before.png` and `after.png` at the same size. Check that the words have an even rhythm, punctuation reads clearly and intentional overlaps survive. Examine `report.json` for individual glyph measurements, advance changes, old and new pair values, clearance estimates and [specimen diagnostics](specimen.md). The default command writes only these review files.

The target optical gap defaults to 70. Try `--gap 25` for a tightly set headline or `--gap 95` for more air. Valid targets range from 10 to 160. Add `--locked AV` to preserve the advances of A and V and every pair involving either character. The input's existing `locks.json` protections always apply.

## Export a proposal

When satisfied, repeat the command with the same input and settings, a fresh destination and `--accept`. This recalculates the adjustments from the input on disk. Check the new previews again if the input has changed.

```sh
python -m typecraft.spacing --proof complete --output spaced \
  --sample "AV To nn OO o., Tonic AVATAR" --accept
```

The `accepted` directory contains a static `proof.ttf`, its specimen, the brief, the locks, `source.json` with adjusted advances and `kerning.json` with the pair adjustments. The input directory stays unchanged. A partial proof retains its original coverage.

Use `--proof spaced/accepted` to test another sample. Existing pairs outside the sample are preserved. Keep the pair file together with the source. Version 4 [projects](revise.md) and the ordinary vector compiler retain source advances only. Apply spacing after drawing edits and keep the accepted TTF for use in applications with OpenType kerning enabled.

## How the proposals work

- Typecraft measures the actual outline bounds and samples horizontal ink profiles at 200 pixels per em. It estimates the usual optical gap from the lower quartile of shared scanlines. The closest approach also checks adjacent rows. Pairs without shared rows receive no adjustment.
- Only glyphs leading a measured pair can receive advance changes. Each change is bounded to 32 units per pass. The algorithm accounts for left overhangs elsewhere in the font and leaves advances fixed before a locked neighbor in the sample or an existing pair outside it.
- Each pair value is a signed adjustment bounded to 100 units in either direction. The engine aims to maintain at least 15 units of clearance or the requested gap if it is smaller. The bounds can prevent a large collision from being fully repaired.
- Typecraft writes the OpenType GPOS `kern` feature and checks the final TTF with Fontcel, OpenType Sanitizer and HarfBuzz shaping for every exported pair. It rejects missing characters in the sample and new specimen issues. Existing collisions may remain. A single proof at 96 pixels per em cannot establish quality in all words and sizes.

## Python API

`propose_spacing(source, sample, locks=(), gap=70, pairs=None)` returns a detached candidate with `source`, `pairs`, `report`, `font` bytes and `before` and `after` PNG bytes. To rebuild, use `typecraft.spacing.compile_spaced(source, pairs)` with the accepted source and a dictionary such as `{"AV": -60, "To": -40}`. Supply up to 512 distinct pair keys of two covered printable ASCII characters excluding spaces. Omit zero adjustments. Each effective advance must stay positive.
