# Designing decorative outlines

In regular chat, try **Make a Halloween font**. Type **HALLOWEEN** in the specimen. Follow with **Make the drips shorter**, **Make it 10% wider** or **Add spikes to A**. Use **Clear all** in the Decorations panel to return to the current base design. Undo brings the decorations back. These commands run locally.

For original shapes select **Ask a model** and describe a change. Try prompts such as “Cut a diamond out of the middle of the capital I”, “Add a curved devil horn to each capital” or “Redraw the O as a rounded diamond with a smaller diamond hole”. Follow up by describing how the shape should change. Model results vary. Inspect the preview, use Undo if needed, or choose **Edit outline** on a letter to refine and lock its exact curves.

## How it works

The provider proposes a short recipe. Typecraft applies that recipe locally to each requested letter after generating the font and applying letter transforms. The provider receives the current decoration recipes in subsequent requests. It never needs the raw font, locked drawings or glyph control points. A drawing you lock takes precedence over the generated alternative until you unlock it.

A recipe can target `uppercase`, `lowercase`, `all` (A–Z and a–z), or distinct case-sensitive letters such as `AHR`. Repeating an effect updates it for the requested letters. Different effects stack. A replacement resets earlier effects for those letters. Clearing a target leaves the rest of the font alone.

| Effect | Geometry |
| --- | --- |
| `drips`, `spikes` | Attach curved drops at the bottom or points at the top of strokes. Set `size` to 20–180 font units. |
| `top`, `bottom` | Repeat a custom `path` at detected edge anchors. The root is at y = 0 and the tip extends outward toward y = 100. Set `size` to 20–180 font units. |
| `add`, `cut` | Union a custom path with the letter or subtract the path from the ink. |
| `replace` | Redraw the entire outline in the original letter’s bounding box. Retain its advance. |

```json
{"operations":[
  {"op":"decorate","target":"uppercase","effect":"drips","size":125},
  {"op":"decorate","target":"I","effect":"cut","path":"M50 32 L80 50 L50 68 L20 50 Z"},
  {"op":"decorate","target":"A","effect":"top","size":100,"path":"M0 0 Q50 20 100 100 L100 0 Z"},
  {"op":"clear","target":"Q"}
]}
```

Paths use a 100 × 100 box. For whole-letter operations, the top left is (0, 0) and the bottom right is (100, 100). Coordinates may extend from −50 to 150. Absolute M, L, H, V, Q and C commands specify moves, lines, quadratic curves and cubic curves. Close each contour with Z. Use nested contours for holes with even-odd fill. Typecraft parses numeric shape data only. SVG files, markup, links, scripts and external resources are unsupported.

## Limits

Keep paths at most 2,048 characters, with up to 80 commands and eight contours. The document holds up to 16 active layers. Each finished letter must fit the outline editor’s 16 contours and 128 nodes. If a request erases a letter or exceeds the geometry limits, simplify the motif or reduce the number of layers. Inspect narrow letters, accents and adjacent letters for collisions. Custom motifs can extend beyond the original advance.

Projects store instructions in format version 3 and reopen offline. Static TTF, OTF and WOFF2 contain the final outlines. Decorations can change topology, so the studio hides variable export until you clear them.
