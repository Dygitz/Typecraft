# Typecraft

Design a font on your computer. Start from a preset or [ask a model to draw new letters](docs/original-studio.md). Refine individual letters and export a real font. Offline editing requires no account, network connection or API key after setup.

**Current status** · The local React studio and CLI share a [small English vocabulary](docs/prompts.md), a Python compiler and [portable projects](docs/projects.md). The studio also supports [optional model providers](docs/providers.md). Find [desktop builds for Mac, Windows and Linux](docs/releases.md) with native dialogs and a bundled worker.

[System design](docs/system-design.md) · [Roadmap](docs/roadmap.md) · [Issues](https://github.com/Dygitz/Typecraft/issues) · [Pull requests](https://github.com/Dygitz/Typecraft/pulls)

## Try it

Start with Python 3.12 and Git. Clone this repository, then follow the [compiler setup](docs/compiler.md#developer-setup) in the same terminal. It installs the Python dependencies and sets the paths to two pinned source checkouts. Keep that terminal open and run the commands below from the Typecraft root.

### Local studio

For Linux x86-64, see the [desktop build instructions](docs/desktop.md). For browser development, use the steps below.

Install Node.js 24, then start the local preview.

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
```

Open the loopback address printed by Vite. Try `Create a geometric font called Vega`, then `Tilt the R by 12 degrees` and `Make it 10% wider`. Click the specimen to type your own sample. Select a letter in the grid and choose **Edit outline** to [move nodes and lock a drawing](docs/glyphs.md), or use **History** to restore an earlier design.

To start from scratch, choose **New design**. Enter a prompt like `Melting candy letters for a Halloween sign` and try `BOO` as the starting sample. Select a model, preview the result and accept it before expanding the alphabet. See [original lettering in the studio](docs/original-studio.md) for the full workflow.

For preset editing, try `Make a Halloween font` in regular chat, then `Make the drips longer`. For a shape of your own, choose **Ask a model** and describe the curves or cutouts you want. [Decorations](docs/decorations.md) regenerate with the font and export in static TTF, OTF and WOFF2.

For presets, **Save project** downloads an editable `.typecraft` archive. Prompt text is optional. **Open** resumes the design and its history. **Export** offers static TTF, OTF and WOFF2, plus [variable TTF and WOFF2](docs/variable.md) with a continuous weight axis from Regular (400) to Bold (700). The studio preview stays at Regular. Open Export again to review validation results for this revision. Locked drawings have only a Regular outline. Keep them for static export or save a copy and unlock them before building a variable family. Save before reloading or closing the tab. Sample text and zoom belong to the current view.

Each tab runs its own [Python worker](docs/worker.md) through a loopback-only Vite bridge. To choose an interpreter, set `TYPECRAFT_PYTHON` to its absolute path. The static build alone has no worker connection.

### Command line

```sh
python -m typecraft
```

Try these lines one at a time. A successful edit prints the revised recipe after the font passes validation.

```text
Create a geometric font called Orbit
Tilt the R by 12 degrees
Make it 15% wider and slightly heavier
/show
/undo
/redo
/export Orbit.ttf
/export Orbit.woff2
/export Orbit.otf
/export-variable Orbit-Variable.ttf
/export-variable Orbit-Variable.woff2
/quit
```

The tilt is reapplied when the base font gets wider. Use the TTF in desktop apps and the WOFF2 on the web. Choose a new filename for every export. A failed prompt leaves the last successful design available. Use `/save Orbit.typecraft` before quitting and `/open Orbit.typecraft` to resume.

For a reproducible build, pass each instruction separately. This writes a single Regular face.

```sh
python -m typecraft -p "Use rounded" -p "Rename it to Lumen" -p "Make it 5% narrower" -o Lumen.ttf
```

### Experimental original lettering

The [prompt-to-proof CLI](docs/proof.md) can ask a model to draw up to eight distinct letters from scratch. It produces a small TTF, editable vector source, a rendered sample and diagnostics. The [studio](docs/original-studio.md) uses the same generation engine. Once you like the sample, [expand it in batches](docs/expand.md) to cover the 95 printable ASCII characters, including space. Review the consistency warnings before using the font. Generated projects support [revisions](docs/revise.md) and [checked static TTF exports](docs/quality.md).

## Development

The [document](docs/document.md) and [prompt](docs/prompts.md) modules use the standard library. Run the tests from the repository root after the [compiler setup](docs/compiler.md#developer-setup).

```sh
python -m unittest discover -s tests -v
```

For a core-only run, set `PYTHONPATH=engine` and use the same command. Real font tests skip when upstream checkouts are missing. CI installs the dependencies and runs the real compiler.

For the studio, keep the compiler environment active. After installing frontend dependencies, run the build and browser test.

```sh
cd frontend
npm run build
npx playwright install chromium --only-shell
npm test
```

Contributors can pick [a roadmap issue](https://github.com/Dygitz/Typecraft/issues), include tests for the change and submit one focused pull request. Use synthetic project data and keep personal fonts, credentials and local builds out of commits.

## Credits and license

[MIT](LICENSE) for Typecraft's original code. Typecraft builds on [Punchcutter](https://github.com/byrishi/punchcutter) for character construction and [Fontcel](https://github.com/petermiller310/fontcel) for editing and compilation. See [third-party notices](THIRD_PARTY.md). Fonts that you import may carry their own licensing terms.
