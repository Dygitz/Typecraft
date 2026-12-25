"""Data-only, replayable outline edits. No SVG documents, scripts or file references."""
import re
import string
from collections.abc import Mapping
from types import MappingProxyType

GROUPS = {"uppercase": string.ascii_uppercase, "lowercase": string.ascii_lowercase,
          "all": string.ascii_letters}
SHAPES = ("add", "cut", "replace")
EDGES = ("top", "bottom")
STYLES = ("drips", "spikes")
_TOKEN = re.compile(r"[MLHVQCZ]|-?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")
_ARITY = dict(M=2, L=2, H=1, V=1, Q=4, C=6, Z=0)


def letters(target):
    if not isinstance(target, str):
        raise ValueError("Expected a letter or group")
    if target in GROUPS:
        return GROUPS[target]
    if not re.fullmatch("[a-zA-Z]{1,52}", target) or len(set(target)) != len(target):
        raise ValueError("Use uppercase, lowercase, all or distinct Latin letters")
    return target


def commands(path):
    """Parse absolute path commands in a 100 by 100 local coordinate space."""
    if not isinstance(path, str) or not 1 <= len(path) <= 2048:
        raise ValueError("Expected a short outline path")
    tokens = []
    end = 0
    for match in _TOKEN.finditer(path):
        if path[end:match.start()].strip(" ,\t\r\n"):
            raise ValueError("Use absolute M L H V Q C Z path commands")
        tokens.append(match[0])
        end = match.end()
    if path[end:].strip() or not tokens or tokens[-1] != "Z":
        raise ValueError("Close each outline with Z")
    result = []
    i = contours = 0
    cmd = None
    while i < len(tokens):
        if tokens[i] in _ARITY:
            new = tokens[i]
            if (new == "M") != (cmd is None) or (new == "Z" and result[-1][0] == "M"):
                raise ValueError("Each contour needs a move, edges and a close")
            cmd = new
            i += 1
        if cmd is None:
            raise ValueError("Begin a contour with M")
        count = _ARITY[cmd]
        coords = tuple(map(float, tokens[i:i + count]))
        if len(coords) != count or any(not -50 <= n <= 150 for n in coords):
            raise ValueError("Outline coordinates must be between -50 and 150")
        result.append((cmd, coords))
        contours += cmd == "M"
        if len(result) > 80 or contours > 8:
            raise ValueError("Simplify the outline path")
        i += count
        if cmd == "M":
            cmd = "L"
        elif cmd == "Z":
            cmd = None
    return result


def validate(edit):
    if not isinstance(edit, Mapping) or edit.get("op") != "decorate":
        raise ValueError("Expected an outline decoration")
    effect = edit.get("effect")
    fields = {"op", "target", "effect"}
    letters(edit.get("target"))
    if effect in EDGES + STYLES:
        fields.add("size")
        size = edit.get("size")
        if type(size) not in (int, float) or not 20 <= size <= 180:
            raise ValueError("Choose a decoration size from 20 to 180")
    if effect in EDGES + SHAPES:
        fields.add("path")
        commands(edit.get("path"))
    if edit.keys() != fields or effect not in EDGES + SHAPES + STYLES:
        raise ValueError("Invalid decoration fields")
    return MappingProxyType(dict(edit))


def layers(raw):
    if not isinstance(raw, list) or len(raw) > 16:
        raise ValueError("Use up to 16 decoration layers")
    return tuple(validate(edit) for edit in raw)


def revise(current, edit):
    """Update just the targeted letters, preserving other scopes and layer order."""
    if edit["op"] == "clear":
        if edit.keys() != {"op", "target"}:
            raise ValueError("Unexpected clear fields")
    else:
        validate(edit)
    scope = set(letters(edit.get("target")))
    # Resizing a layer should not move it above a later cutout.
    if edit["op"] != "clear" and edit["effect"] != "replace":
        for index, layer in enumerate(current):
            if layer["effect"] == edit["effect"] and layer["target"] == edit["target"]:
                return [*current[:index], edit, *current[index + 1:]]
    result = []
    for layer in current:
        if edit["op"] != "clear" and edit["effect"] not in ("replace", layer["effect"]):
            result.append(layer)
            continue
        old = letters(layer["target"])
        keep = "".join(c for c in old if c not in scope)
        if keep:
            result.append(layer if keep == old else dict(layer, target=keep))
    if edit["op"] != "clear":
        result.append(edit)
    return result
