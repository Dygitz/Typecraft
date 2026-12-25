"""Local single-line proofs from the actual glyphs selected by HarfBuzz."""

import io
import math
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import uharfbuzz as hb
from fontcel.opentype import find_ots_sanitize
from PIL import Image, ImageChops

_PPEM = 96
_MARGIN = 12
_FONT_LIMIT = 8 * 1024 * 1024


def _sanitize(data):
    exe = find_ots_sanitize()
    if not exe:
        raise RuntimeError("OpenType Sanitizer is required for proofs")
    with TemporaryDirectory(prefix="typecraft-proof-") as folder:
        source = Path(folder, "input.ttf")
        output = Path(folder, "checked.ttf")
        source.write_bytes(data)
        try:
            subprocess.run([exe, source, output], check=True, timeout=10,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            raise ValueError("Font did not pass OpenType Sanitizer") from exc
        if not output.is_file() or not 0 < output.stat().st_size <= _FONT_LIMIT:
            raise ValueError("Invalid sanitized font size")
        return output.read_bytes()


def _sprite(font, gid, scale, x, y):
    """Return a tight alpha mask and its box relative to the baseline, y down."""
    draw = hb.RasterDraw()
    draw.transform = (scale, 0, 0, scale, x, -y)
    extents = font.get_glyph_extents(gid)
    if not extents or not draw.set_glyph_extents(extents):
        return None, None
    area = draw.extents
    if area.width > 512 or area.height > 512:
        raise ValueError("Glyph exceeds the proof size limit")
    if not draw.draw_glyph_or_fail(font, gid):
        return None, None
    raster = draw.render()
    if raster is None:
        raise ValueError("Could not rasterize glyph")
    # HarfBuzz stores A8 scanlines bottom up, with optional row padding.
    area = raster.extents
    mask = Image.frombytes("L", (area.width, area.height), raster.buffer,
                           "raw", "L", area.stride, -1)
    box = mask.getbbox()
    if not box:
        return None, None
    left, top = area.x_origin, -area.y_origin - area.height
    return mask.crop(box), [left + box[0], top + box[1], left + box[2], top + box[3]]


def _collision(a, mask_a, b, mask_b):
    """Find actual shared ink, ignoring light antialiasing at the edges."""
    if not a or not b:
        return False
    left, top = max(a[0], b[0]), max(a[1], b[1])
    right, bottom = min(a[2], b[2]), min(a[3], b[3])
    if left >= right or top >= bottom:
        return False

    def region(box, mask):
        return mask.crop((left - box[0], top - box[1], right - box[0], bottom - box[1]))

    return ImageChops.darker(region(a, mask_a), region(b, mask_b)).getextrema()[1] >= 128


def render_specimen(font_bytes: bytes, text: str) -> tuple[bytes, dict]:
    """Proof one horizontal run at 96 ppem. Return PNG bytes and JSON-safe evidence."""
    if (not isinstance(font_bytes, bytes) or len(font_bytes) > _FONT_LIMIT
            or not font_bytes.startswith(b"\x00\x01\x00\x00")):
        raise ValueError("Expected a TrueType font up to 8 MiB")
    if not isinstance(text, str) or not 1 <= len(text) <= 64 or not text.isprintable():
        raise ValueError("Use 1 to 64 printable characters on one line")

    font = hb.Font(hb.Face(_sanitize(font_bytes)))
    scale = _PPEM / font.face.upem
    buf = hb.Buffer()
    buf.add_str(text)
    buf.language = "und"
    buf.guess_segment_properties()
    hb.shape(font, buf)
    if not 1 <= len(buf) <= 128:
        raise ValueError("Expected 1 to 128 shaped glyphs")

    upper = font.get_metric_position(hb.OTMetricsTag.HORIZONTAL_CLIPPING_ASCENT)
    lower = font.get_metric_position(hb.OTMetricsTag.HORIZONTAL_CLIPPING_DESCENT)
    if upper is None or lower is None:
        raise ValueError("Missing font clipping metrics")
    line_top, line_bottom = -math.ceil(upper * scale), math.ceil(lower * scale)
    left, top, right, bottom = 0, line_top, 0, line_bottom
    glyphs, masks, issues = [], [], []
    pen = 0
    for index, (info, pos) in enumerate(zip(buf.glyph_infos, buf.glyph_positions)):
        gid, cluster = info.codepoint, info.cluster
        x, y = (pen + pos.x_offset) * scale, -pos.y_offset * scale
        pen += pos.x_advance
        if abs(x) > 8192 or abs(y) > 512 or abs(pen * scale) > 8192:
            raise ValueError("Position exceeds the proof size limit")
        mask, box = _sprite(font, gid, scale, x, y)
        if not gid:
            issues.append({"code": "missing", "glyph": index})
        elif not box and not text[cluster].isspace():
            issues.append({"code": "blank", "glyph": index})
        if box:
            left, top = min(left, box[0]), min(top, box[1])
            right, bottom = max(right, box[2]), max(bottom, box[3])
            if box[1] < line_top or box[3] > line_bottom:
                issues.append({"code": "overflow", "glyph": index})
            for other, previous in enumerate(glyphs):
                if (gid and previous["gid"] and previous["cluster"] != cluster
                        and _collision(box, mask, previous["ink"], masks[other])):
                    issues.append({"code": "collision", "glyph": index, "other": other})
        glyphs.append({"gid": gid, "cluster": cluster, "x": x, "y": y,
                       "advance": pos.x_advance * scale, "ink": box})
        masks.append(mask)

    left = min(left, math.floor(pen * scale)) - _MARGIN
    right = max(right, math.ceil(pen * scale)) + _MARGIN
    baseline = _MARGIN - top
    width, height = right - left, baseline + bottom + _MARGIN
    if width > 8192 or height > 512:
        raise ValueError("Specimen exceeds the proof size limit")
    image = Image.new("L", (width, height), 255)
    for item, mask in zip(glyphs, masks):
        item["x"] -= left
        item["y"] += baseline
        if box := item["ink"]:
            item["ink"] = [box[0] - left, box[1] + baseline, box[2] - left, box[3] + baseline]
            image.paste(0, tuple(item["ink"]), mask)

    png = io.BytesIO()
    image.save(png, format="PNG")
    return png.getvalue(), {
        "width": width, "height": height, "baseline": baseline, "ppem": _PPEM,
        "clip": [baseline + line_top, baseline + line_bottom],
        "glyphs": glyphs, "issues": issues,
    }
