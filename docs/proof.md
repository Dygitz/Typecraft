# Original lettering from a prompt

For the desktop workflow see [New design](original-studio.md).

Try a few letters before committing to an entire alphabet. This experimental command asks a model for a [design brief](design-brief.md), then asks it to draw the requested letters. Typecraft compiles a static TTF locally from those [original outlines](vector.md) and [renders a proof](specimen.md) from that file.

Use the [developer setup](compiler.md#developer-setup) and an OpenAI-compatible chat model that can return JSON. The regular studio and offline CLI continue to edit preset-based projects. This command produces a subset. You can [review it locally or request a visual critique](review.md) before accepting corrections.

## Try a local model

Start a trusted local service and substitute its model identifier. Choose a new output directory whose parent already exists.

```sh
python -m typecraft.proof \
  --kind local --endpoint http://127.0.0.1:11434/v1/chat/completions \
  --model your-model --family "Night Candy" --sample "BOO BOO" \
  --prompt "A spooky candy shop with melting round letters" \
  --output night-candy
```

For a broader first look, try the default sample `HOno`. It shows how straight and round shapes relate across cases. The sample can contain up to 32 characters with one to eight distinct ASCII letters plus spaces. Case matters. Repeated letters share an outline. Start with two or three distinct letters if the model struggles to return complete paths.

## Try a cloud provider

Install the [provider dependencies and save a key in the OS keychain](providers.md#cloud-service) for the exact URL. Invoke this command only if you want to send the prompt and design data to Groq. The provider may store that data or charge for requests.

```sh
python -m typecraft.proof \
  --kind cloud --endpoint https://api.groq.com/openai/v1/chat/completions \
  --model openai/gpt-oss-120b --family "Midway" --sample "SHOW" \
  --prompt "Hand-painted signs for a haunted carnival" \
  --output midway
```

Both modes use two model calls. Each can retry once under the [provider rules](providers.md#data-and-recovery), for at most four HTTP attempts. Each call includes the chosen model and fixed instructions. The first sends the prompt. The second sends the same prompt, validated brief and distinct letters in order of first appearance. The endpoint can infer sample text from those letters. Family name, output paths and project data stay local unless included in the prompt. Avoid sensitive prompts in shell history. A loopback service may forward requests.

## Inspect the result

| File | What to look for |
| --- | --- |
| `specimen.png` | Check the letter shapes and whether the design matches your request. |
| `report.json` | Review the covered letters, sample, ink positions, collisions and vertical overflow. |
| `proof.ttf` | A Regular face containing just the requested letters, space and a missing-glyph box. Other apps may substitute unrelated fonts for missing characters. |
| `brief.json` | Inspect shared proportions, stroke guidance and constraints. The descriptions may echo your prompt. |
| `source.json` | Edit advances and paths, then pass the decoded object to `compile_vector` to rebuild offline. |

Incomplete coverage, blank letters, malformed geometry or failed sanitization stop the proof. No paid correction pass runs automatically. Existing directories are never reused. A successful compile cannot certify that a glyph looks like its intended letter. Review the image, even when there are no diagnostic findings.

For a reproducible check, run `python -m unittest discover -s tests -p test_proof.py -v`. The tests simulate provider replies while compiling and inspecting real files. They do not require credentials or establish live model quality.
