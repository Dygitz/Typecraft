# Font compiler

The Python entry point `typecraft.compiler.compile_font(document, format="ttf")`
returns validated font bytes. It supports static Regular `ttf`, `woff2` and
`otf`, plus [variable weight exports](variable.md) as `vttf` or `vwoff2`.
Compilation runs locally without an AI provider or a Fontcel server.

## Developer setup

Use Python 3.12 from the repository root. The following POSIX commands keep
upstream sources outside Typecraft. They check out the specific revisions this
adapter targets. No changes to either checkout are required.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-engine.txt

deps="$(mktemp -d)"
git clone https://github.com/byrishi/punchcutter.git "$deps/punchcutter"
git -C "$deps/punchcutter" checkout --detach 1aa63e9aeb9e05c41bb7cd59f6a42a1fb36ccedc
git clone https://github.com/petermiller310/fontcel.git "$deps/fontcel"
git -C "$deps/fontcel" checkout --detach 6387bc133c3f42f2022283b4dd554751f814d28f
export PYTHONPATH="$PWD/engine:$deps/punchcutter/skills/punchcutter/scripts:$deps/fontcel"
python -m unittest discover -s tests -p 'test_compiler.py' -v
```

Keep the paths on `PYTHONPATH` for the session. On Windows, separate the
three directories with semicolons. If the Windows sanitizer executable is
outside `PATH`, set `FONTCEL_OTS_SANITIZE` to its full .exe path. The integration
test skips when the upstream packages are absent. Check that it runs when
validating a release.

## Example

```python
from pathlib import Path
from typecraft.compiler import compile_font

document = {
    "family": "Orbit Sans",
    "preset": "geometric",
    "design": {"width": 1.05, "a": "single"},
    "overrides": [
        {"glyph": "R", "op": "slant", "value": 12},
        {"glyph": "R", "op": "advance", "value": 45},
    ],
}
Path("OrbitSans-Regular.ttf").write_bytes(compile_font(document))
Path("OrbitSans-Regular.woff2").write_bytes(compile_font(document, "woff2"))
```

Use `family` and `preset` on every call. Missing `design` and `overrides`
default to an empty object and list. Valid presets are geometric, grotesque,
humanist, rounded, slab, technical, condensed and contrast.

The compiler accepts global stem, width, soften, spacing, roundness,
contrast, slant and lowercase a settings. Overrides apply in order to
individual A–Z and a–z characters. Slant uses degrees and advance adds font
units to the current width. Relative edits replay against the newly generated
letter on every build. Accented composites can reference the edited glyph.
The calling application retains the recipe and revision history.

## Build path and failure behavior

1. Validate inputs and construct a narrow Punchcutter specification. Reject
   unknown properties, including file paths and custom Python glyph scripts.
2. Generate a Regular UFO and, for variable output, a Bold UFO in a private
   temporary directory. Skip Punchcutter's binary compilation and CLI.
3. Alias unsupported kerning group IDs such as `public.kern1.a.ss01` in the
   temporary copy. Rewrite both sides of pair references. Keep original glyph
   names and group membership intact.
4. Annotate explicit collapsed handles and load the sources into Fontcel.
   Resolve the new glyph IDs by character and apply overrides to each master.
5. Compile the edited family and check the bytes with Fontcel and OpenType
   Sanitizer before returning them.

Call this synchronous function in a worker. Each call performs a full build.
Invalid requests raise `ValueError`. Missing dependencies, build errors and
failed validation raise `RuntimeError`. On failure keep the last good preview
and avoid committing the candidate revision. Pass an empty dict as `report`
to receive the selected format, number of validation checks and any warnings.
