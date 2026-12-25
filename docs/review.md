# Review an original proof

Compare a [proof](proof.md) with a suggested correction before accepting it. Typecraft rebuilds the font from `source.json` and `brief.json` and renders the requested sample itself. An older preview image in the folder can be stale, so the reviewer never uploads that file.

## Inspect locally

After [developer setup](compiler.md#developer-setup), try the following using the Night Candy proof. Choose a new output directory for each review.

```sh
python -m typecraft.review --proof night-candy --sample "BOO BOO" \
  --targets B --locked O --output check
```

Open `check/review.html` to see the actual specimen, selected outlines, style guidance and [local findings](specimen.md). The directory also contains `before.png` and the measurements in `before.json`. This mode works offline with no key or model. If your provider accepts only text, use this mode and manual fixes below.

Select one to three distinct characters that appear in the sample. Case matters. An optional `locks.json` in the input directory lists protected characters, for example `["O"]`. The `--locked` option adds to these locks. All other characters outside the selected targets stay unchanged too.

## Request one visual critique

Use a trusted chat completions endpoint and a model that supports image input as an inline PNG and can reply with JSON. Replace the example model name with one available on your machine.

```sh
python -m typecraft.review --proof night-candy --sample "BOO BOO" \
  --targets B --locked O --output critique --kind local \
  --endpoint http://127.0.0.1:11434/v1/chat/completions --model your-vision-model
```

1. Open the displayed `review.html` link. Check the destination, model, instructions, exact specimen, sample text, target outlines and brief excerpt. Other letters in the image are visible to the provider. The brief may echo your prompt. Typecraft omits the concept field, original conversation, project paths, family name, font binary, unrelated path data and local findings.
2. Type `SEND` only if you agree to share this content. Press Enter to decline. A service on loopback can forward data. Cloud mode uses `--kind cloud`, an HTTPS URL and the [keychain entry](providers.md#cloud-service) for that exact URL. The service may retain data or charge for usage. There is one model call and at most one transport retry. Typecraft never automatically sends the revised image.
3. If fixes are proposed, open `compare.html` and inspect the before and after specimens, replacements, reasons and findings. Type `ACCEPT` to write the validated result under `critique/accepted/`, or press Enter to reject the batch. The input proof stays unchanged. A provider that returns no fixes ends the review immediately.

## Propose fixes offline

Copy a selected glyph's `advance` and `path` from `source.json`, modify the [drawing](vector.md) or spacing, and add a one-line reason of up to 240 characters. For example, a correction for a different proof containing the letter I could look like this.

```json
{
  "fixes": {
    "I": {
      "advance": 220,
      "path": "M60 0 L60 700 L160 700 L160 0 Z",
      "reason": "Give the stem equal sidebearings of 60 units."
    }
  }
}
```

Save this as `fixes.json` and use `--manual fixes.json` instead of provider options. The same validation and acceptance step applies without a model call.

```sh
python -m typecraft.review --proof ice --sample HI --targets I \
  --manual fixes.json --output spacing
```

## Limits and recovery

- The proof source, brief, locks and review pages must remain unchanged during review. A late response or stale approval is discarded. Ctrl+C stops the session. It cannot retract a request already sent.
- A protected edit, malformed path, invalid font, visually identical proof or new diagnostic on the same sample blocks the batch. Existing findings can remain. A single sample at 96 pixels per em cannot establish legibility, style fidelity or quality at other sizes. Inspect the actual changes.
- Acceptance writes `source.json`, `brief.json`, `locks.json`, `proof.ttf`, `specimen.png` and `report.json` in a new `accepted` directory. Use that directory for a later review. Local review pages remain on disk, even after rejection, and can contain sensitive design data.
