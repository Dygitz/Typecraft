# Expand an approved proof

The experimental Python command grows an [original proof](proof.md) into a static display font. It covers 26 uppercase letters, 26 lowercase letters, ten digits and all 32 ASCII punctuation marks and symbols. The compiler supplies space. Accented letters, additional scripts and automatic kerning are outside this coverage plan.

## Start with a few letters

Use the [compiler setup](compiler.md#developer-setup) and inspect the original specimen first. Passing a directory as `--proof` approves **every** drawing in its `source.json` for this expansion. The command preserves those paths and advances, copies the validated `brief.json` and carries forward any explicit `locks.json` list. For example, `["H","o"]` keeps these two drawings locked for later editing. Approval during expansion does not add permanent locks.

Choose a trusted [provider](providers.md) and a fresh destination. This example starts with the Night Candy proof and requests one batch of up to four missing characters.

```sh
python -m typecraft.expand --proof night-candy --output first-pass \
  --kind local --endpoint http://127.0.0.1:11434/v1/chat/completions \
  --model your-model --max-batches 1
```

The command processes uppercase, lowercase, digits and punctuation in that order, skipping existing drawings. It prints the covered count and exact missing characters after every checkpoint. Review `proof.ttf` and `report.json` before spending more requests. A partial TTF contains just the completed characters, space and the missing-glyph box.

Each call sends the selected model name, fixed drawing instructions, the design brief, up to four approved paths with advances, and the requested characters. References favor H, O, n and o to show straight strokes and curves in both cases. Remaining slots use the first approved characters in coverage order. The brief may echo the original prompt. Paths on disk, family name, locks and credentials stay out of the model input. Cloud mode uses the saved key for the selected URL to authenticate. A local service may forward requests.

`--max-batches` defaults to one. A limit of 24 permits at most 24 model calls and 48 HTTP attempts, including [transport retries](providers.md#data-and-recovery). A provider may charge for each attempt. The command stops early when coverage is complete or a batch fails. It never substitutes preset outlines.

## Continue or recover

Keep the original approved directory. Use Ctrl-C to interrupt a run. After a successful checkpoint the output directory is resumable, even if a later request, verification or write fails. Use a **new destination** for each invocation. Resume from the last committed batch with the same approved drawings, locks and brief.

```sh
python -m typecraft.expand --proof night-candy --resume first-pass --output complete \
  --kind local --endpoint http://127.0.0.1:11434/v1/chat/completions \
  --model your-model --max-batches 24
```

To recover a partial font offline, omit the provider options and set the budget to zero.

```sh
python -m typecraft.expand --proof night-candy --resume first-pass \
  --output recovered --max-batches 0
```

Resume reads `checkpoint.json`. If you have manually edited the generated `source.json`, review those changes and start a new expansion with its containing directory as `--proof`. This makes the revised shapes approved references. Cancelling cannot retract a request already sent.

## Interpret the checks

Each batch must return exactly the requested characters. The engine recompiles and validates the entire candidate and checks for visible ink before replacing its checkpoint. A model cannot replace approved letters or any completed batch through this command.

The report lists `approved`, `covered`, `missing`, the number of new `batches`, and review suggestions in `issues`. Measurements use the compiled font at 250 pixels per em and report distances in font units. Check for large deviations in letter heights or advances, excessive overshoot on round shapes, and unusual stem thickness sampled on the left side of selected letters. Other warnings identify duplicate bitmaps or straight-sided round forms when an approved round reference uses curves. Decorative drips, slant, sharp corners or optical adjustments can trigger these warnings intentionally. A clean report cannot confirm legibility or artistic consistency.

For integration, `typecraft.expand.expand_proof(proof, config, output=..., resume=..., max_batches=...)` accepts directory paths as `pathlib.Path` objects and returns the report. Supply a zero-argument `cancelled` callback and a `progress(status)` callback for interactive use. Use `config=None` with a zero budget. Run `python -m unittest discover -s tests -p test_expand.py -v` for real font checks with scripted provider responses.
