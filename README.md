# Typecraft

Design a font on your computer. Start from a preset, change proportions, refine individual letters and export a real font. No account, network connection or API key is required after setup.

**Current status** · The local Python command-line editor is the first working prototype. It understands a [small English vocabulary](docs/prompts.md). The React editor, Tauri installers, saved projects and optional language models are on the [roadmap](docs/roadmap.md).

[System design](docs/system-design.md) · [Issues](https://github.com/Dygitz/Typecraft/issues) · [Pull requests](https://github.com/Dygitz/Typecraft/pulls)

## Try it

Start with Python 3.12 and Git. Clone this repository, then follow the [compiler setup](docs/compiler.md#developer-setup) in the same terminal. It installs the Python dependencies and sets the paths to two pinned source checkouts. From the Typecraft root, run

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
/quit
```

The tilt is reapplied when the base font gets wider. Use the TTF in desktop apps and the WOFF2 on the web. Choose a new filename for every export. A failed prompt leaves the last successful design available. **History stays in memory for this session.** Export before quitting.

For a reproducible build, pass each instruction separately. This writes a single Regular face.

```sh
python -m typecraft -p "Use rounded" -p "Rename it to Lumen" -p "Make it 5% narrower" -o Lumen.ttf
```

## Development

The [document](docs/document.md) and [prompt](docs/prompts.md) modules use the standard library. Run the tests from the repository root after the [compiler setup](docs/compiler.md#developer-setup).

```sh
python -m unittest discover -s tests -v
```

For a core-only run, set `PYTHONPATH=engine` and use the same command. Real font tests skip when upstream checkouts are missing. CI installs the dependencies and runs the real compiler.

Contributors can pick [a roadmap issue](https://github.com/Dygitz/Typecraft/issues), include tests for the change and submit one focused pull request. Use synthetic project data and keep personal fonts, credentials and local builds out of commits.

## Credits and license

[MIT](LICENSE) for Typecraft's original code. Typecraft builds on [Punchcutter](https://github.com/byrishi/punchcutter) for character construction and [Fontcel](https://github.com/petermiller310/fontcel) for editing and compilation. See [third-party notices](THIRD_PARTY.md). Fonts that you import may carry their own licensing terms.
