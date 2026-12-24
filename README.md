# Typecraft

Design a font on your own computer. Describe a starting point, refine the same letters over several turns, and export an installable font.

**Early development.** The first milestone is a local Python editing loop. The React studio and Tauri installers are planned. There is no hosted service, account requirement or release to download yet.

## The interaction we're building

> Create a geometric font called Orbit.
> Tilt the R by 12 degrees.
> Make it 15% wider and slightly heavier.

The R should keep its tilt when the family changes. Undo should return to the previous version, and exporting should give you the font you just previewed.

[System design](docs/system-design.md) · [Roadmap](docs/roadmap.md) · [Open pull requests](https://github.com/Dygitz/Typecraft/pulls)

## Development

Use Python 3.12. The core document and offline prompt tests use the standard library. From a checkout with the relevant changes, run

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
```

Compiler integration tests also need local checkouts of the font engines and their Python dependencies. See [the compiler issue](https://github.com/Dygitz/Typecraft/issues/2) for that work. Check the test output for skipped integrations.

Contributors can pick [a roadmap issue](https://github.com/Dygitz/Typecraft/issues), include tests for the change, and submit one focused pull request. Please use synthetic project data and keep personal fonts, credentials and local builds out of commits.

## Credits and license

[MIT](LICENSE) for Typecraft's original code. Typecraft builds on [Punchcutter](https://github.com/byrishi/punchcutter) for character construction and [Fontcel](https://github.com/petermiller310/fontcel) for editing and compilation. See [third-party notices](THIRD_PARTY.md). Fonts that you import may carry their own licensing terms.
