# Variable weight and OpenType exports

A variable font holds a continuous weight range from Regular (400) to Bold (700). The design, including the starting stem width, determines how heavy these two endpoints look. A consuming app can choose an intermediate weight such as 550. The editor's regular specimen is still the 400 preview.

Choose a format from **Export**, or use these commands in an [interactive session](../README.md#command-line).

```text
Create a geometric font called Orbit
Tilt the R by 12 degrees
/export-variable Orbit-Variable.ttf
/export-variable Orbit-Variable.woff2
/export Orbit.otf
```

Use `/export` for static files and `/export-variable` for variable files. Both commands preserve the active revision. A locked drawing currently has a Regular source only. A variable build lists the letters needing a Bold source and stops before writing. Export a static font to keep those drawings, or save a separate project before choosing **Use generated and unlock** in the [outline editor](glyphs.md).

## How the masters stay compatible

Punchcutter generates Regular and Bold UFOs and a weight designspace. Typecraft records explicit cubic control handles that coincide with their node using Fontcel's UFO handle metadata. A handle can have zero length in one weight and open up in the other. Dropping that first handle would change the topology of the interpolation.

Fontcel matches glyphs by name and rebinds references for this import. Typecraft checks for a complete weight pair and compares contours, components, anchors and handles. It replays relative edits like tilt and spacing separately at each endpoint, updates dependent accents and checks compatibility again. The compiler converts the two sets of cubic outlines to quadratic curves together before building the variable font. A mismatch is reported with the glyph name and reason.

## Validation

Use the [pinned compiler environment](compiler.md#developer-setup) and run

```sh
python -m unittest discover -s tests -p 'test_variable.py' -v
```

The regression suite builds variable TrueType fonts for geometric, grotesque, humanist, rounded, slab, technical, condensed and contrast. It checks the weight axis and named instances, measures the H outline at 400, 550 and 700, and uses HarfBuzz to compare glyph IDs and advances for `RŔAVĽďľť`. The web test decodes WOFF2 and checks that edits to R also reach Ŕ at all three weights.

Results for the default presets with the pinned engines follow. Counts include Fontcel's OpenType Sanitizer check. Any failed check blocks export. Warnings remain visible in the export report.

| Format | Python format name | Checks | Warnings per file |
| --- | --- | ---: | --- |
| Static TrueType | `ttf` | 14 | None |
| Static web | `woff2` | 14 | None |
| Static OpenType CFF | `otf` | 14 | One unused helper, `caronvert` |
| Variable TrueType | `vttf` | 15 | None |
| Variable web | `vwoff2` | 15 | None |

### Why OTF reports caronvert

Punchcutter uses the unencoded `caronvert` component to draw Ľ, ď, ľ and ť. TrueType retains the composite references. In the static CFF export Fontcel expands the component into each letter's outline and retains a separate helper glyph. The layout check cannot reach that standalone glyph through the character map, substitutions or TrueType component references. The CFF regression test checks that each accented character has one more contour than its unaccented base. The warning is reported unchanged so a different reachability problem cannot be masked.

The default slab preset also exposed an accent placement problem. In the generated Regular Ľ, the vertical caron overlapped the projecting top serif and merged with the L during CFF overlap removal. Typecraft moves this component only when it intersects the slab L's upper extent, before either master is imported. In the corrected variable TTF the horizontal gaps at weights 400, 550 and 700 measure 32, 31.5 and 31 font units respectively. The accent stays at least 82 units inside the advance at these weights.

Decorative outlines can change the number of contours and nodes between weights. Export a static font to keep decorations. To export variable fonts, save a copy and clear the decorations first.
