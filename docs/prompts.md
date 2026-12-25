# Offline prompt planner

The planner understands a small English vocabulary without a model, API key or network. It produces proposed edits for a single revision. The caller validates the whole batch against the same document revision before saving.

Try these prompts in sequence.

| Prompt | Expected change |
| --- | --- |
| Create a geometric font called Orbit | Choose the geometric preset and name the family Orbit. |
| Make it 15% wider and slightly heavier | Move width from 1 to 1.15 and stem from 84 to 88.2. |
| Tilt the R by 12 degrees | Add a relative slant to uppercase R. |
| Add 45 units after R | Increase the advance of R by 45 font units. |
| Make it 10% narrower | Change the width to 1.035 while keeping both R edits. |

## Vocabulary

- Start with a preset such as `Use rounded` or `Create a slab font named North Star`. The eight choices are geometric, grotesque, humanist, rounded, slab, technical, condensed and contrast. A preset supplies defaults for fields without explicit edits.
- Rename a family with `Rename it to Orbit Sans`. Names start with a letter or number and allow up to 48 ASCII letters, digits, spaces and hyphens. The word `and` separates instructions.
- Change proportions with `wider`, `narrower`, `heavier`, `bolder`, `lighter`, `thinner`, `looser spacing` or `tighter spacing`. A step is 10% of the current value, or 5% with `slightly`. Specify your own amount with `Make it 7% lighter` or `Increase the spacing by 5%`.
- Set an exact value with `Set width to 1.1`. Other keys include stem, spacing, soften, roundness, contrast and slant. For letter construction try `Make the lowercase a single-storey` or `Make the lowercase a double-story`.
- Address a single letter with `Tilt r by -5°`, `Add 10 units after T` or `Remove 15 units from T`. Letter case matters. Each edit can slant a letter by up to 30 degrees or change its advance by up to 200 units.

Join instructions with commas or `and`. Put the preset first and edit each property at most once per prompt. Requests over 500 characters, unsupported clauses, competing edits or out-of-range changes raise `PromptError`. The caller can ask for clarification without applying a partial result.

## Decorative prompts

Use these as standalone messages. `Dripping capitals` adds 125-unit drips to the uppercase letters while preserving the existing design. `Make a Halloween font` adds dripping capitals and sets narrow, high-contrast proportions. `Add drips` and `Add spikes` keep the current style. Specify a target and optional size in font units with `Add drips to all at 120`, `Add spikes to lowercase` or `Add spikes to AV at 80`. Use `Make the drips shorter`, `Make the spikes longer` or `Clear decorations`. For custom shapes use [Ask a model](decorations.md).

## Python API

Run with `PYTHONPATH=engine` from the repository root.

```python
from typecraft.prompt import plan

snapshot = {"family": "Orbit", "preset": "geometric", "design": {}, "overrides": []}
edits = plan("Make it 15% wider and tilt R by 12 degrees", snapshot)
```

Pass the current validated snapshot to each call. The planner reads it without modifying it. Run the tests with `PYTHONPATH=engine python -m unittest discover -s tests -p test_prompt.py`.
