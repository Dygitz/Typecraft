"""Plan a small, explicit English editing vocabulary offline.

Parse complete clauses so an unsupported part of a request cannot silently
produce a partial edit. The document layer still validates the whole batch.
"""

import re

from .decoration import letters


class PromptError(ValueError):
    """The request needs clarification before it can change the project."""


# Punchcutter 1.3.1 uses these base values when a field isn't in the design.
# Only the three fields supporting relative edits need preset defaults.
_PRESETS = {
    "geometric": {},
    "grotesque": {},
    "humanist": {},
    "rounded": {"spacing": 1.04},
    "slab": {"spacing": 0.9},
    "technical": {"width": 0.98},
    "condensed": {"width": 0.72, "spacing": 1.2},
    "contrast": {},
}
_DEFAULTS = {"width": 1.0, "stem": 84, "spacing": 1.0}
_BOUNDS = {
    "width": (0.7, 1.3),
    "stem": (40, 130),
    "spacing": (0.7, 1.4),
    "soften": (0, 0.32),
    "roundness": (0.5, 0.78),
    "contrast": (0, 0.55),
    "slant": (0, 15),
}
_RELATIVE = {
    "wider": ("width", 1),
    "narrower": ("width", -1),
    "heavier": ("stem", 1),
    "bolder": ("stem", 1),
    "lighter": ("stem", -1),
    "thinner": ("stem", -1),
    "looser spacing": ("spacing", 1),
    "tighter spacing": ("spacing", -1),
}
_FLAGS = re.ASCII | re.IGNORECASE
_NUMBER = r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
_PRESET = re.compile(
    r"(?:(?:create|design|make|use|switch to) )?(?:(?:a|an|the) )?"
    rf"({'|'.join(_PRESETS)})(?: (?:font|typeface|preset))?"
    r"(?: (?:named|called) (.+))?", _FLAGS
)
_RELATIVE_EDIT = re.compile(
    rf"(?:(slightly|{_NUMBER}%) )?({'|'.join(_RELATIVE)})", _FLAGS
)
_ABSOLUTE_EDIT = re.compile(
    rf"set (?:the )?({'|'.join(_BOUNDS)}) to ({_NUMBER})", _FLAGS
)


def _set(key: str, value: str | float) -> dict:
    if key == "family":
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 -]{0,47}", value):
            raise PromptError("Use a name of up to 48 letters, digits, spaces or hyphens.")
    elif key in _BOUNDS and isinstance(value, (int, float)):
        lo, hi = _BOUNDS[key]
        if not lo <= value <= hi:
            raise PromptError(f"Keep {key} between {lo} and {hi}.")
    return {"op": "set", "key": key, "value": value}


def _glyph(letter: str, action: str, delta: float) -> dict:
    limit = 30 if action == "slant" else 200
    if not 0 < abs(delta) <= limit:
        raise PromptError(f"Choose a nonzero {action} change between {-limit} and {limit}.")
    return {"op": "glyph", "glyph": letter, "action": action, "value": delta}


def _edit(clause: str, design: dict) -> dict:
    match = re.fullmatch(r"rename (?:it|the font) to (.+)", clause, _FLAGS)
    if match:
        return _set("family", match[1])

    match = re.fullmatch(
        rf"(?:tilt|slant) (?:the )?([a-z]) by (-?{_NUMBER})(?: degrees?|°)", clause, _FLAGS
    )
    if match:
        return _glyph(match[1], "slant", float(match[2]))

    match = re.fullmatch(
        r"(add|remove) ([0-9]+) units (after|from) ([a-z])", clause, _FLAGS
    )
    if match:
        direction = (match[1].lower(), match[3].lower())
        if direction == ("add", "after"):
            return _glyph(match[4], "advance", int(match[2]))
        if direction == ("remove", "from"):
            return _glyph(match[4], "advance", -int(match[2]))

    match = _ABSOLUTE_EDIT.fullmatch(clause)
    if match:
        return _set(match[1].lower(), float(match[2]))

    words = re.sub(r"^make (?:it |the font )?", "", clause.lower())
    match = re.fullmatch(r"(?:the )?(?:lowercase )?a (single|double)[ -]store?y", words)
    if match:
        return _set("a", match[1])

    spacing = re.fullmatch(
        rf"(increase|decrease) (?:the )?(?:letter )?spacing(?: (slightly|by {_NUMBER}%))?",
        words,
    )
    if spacing:
        amount = (spacing[2] or "").removeprefix("by ")
        adjective = "looser" if spacing[1] == "increase" else "tighter"
        words = f"{amount} {adjective} spacing".strip()

    match = _RELATIVE_EDIT.fullmatch(words)
    if match:
        amount, change = match.groups()
        key, sign = _RELATIVE[change]
        percent = 5 if amount == "slightly" else 10
        if amount and amount.endswith("%"):
            percent = float(amount[:-1])
        if percent <= 0:
            raise PromptError("Use a positive percentage.")
        value = design[key] * (1 + sign * percent / 100)
        return _set(key, round(value, 6))

    raise PromptError(f'Unknown instruction “{clause}”. Try “make it 10% wider”.')


def _ornament(text, document):
    if re.fullmatch(r"(?:(?:make|create|design) (?:it |a )?)?(?:a )?halloween(?: font| theme| typeface)?",
                    text, _FLAGS):
        return [_set("preset", "contrast"), _set("stem", 112), _set("width", .82),
                _set("contrast", .48), _set("spacing", 1.12), _set("slant", 6),
                dict(op="decorate", target="uppercase", effect="drips", size=125)]
    if re.fullmatch(r"dripping (?:capitals|caps|uppercase letters)|make (?:the )?(?:capitals|caps) drip",
                    text, _FLAGS):
        return [dict(op="decorate", target="uppercase", effect="drips", size=125)]
    if text.lower() in ("clear decorations", "remove decorations", "remove all decorations"):
        return [dict(op="clear", target="all")]
    match = re.fullmatch(r"add (drips|spikes)(?: to (uppercase|lowercase|all|[a-z]+))?"
                         r"(?: at ([0-9]{1,3}))?", text, _FLAGS)
    if match:
        effect, target, size = match.groups()
        target = target or "uppercase"
        if target.lower() in ("uppercase", "lowercase", "all"):
            target = target.lower()
        try:
            letters(target)
        except ValueError as exc:
            raise PromptError(str(exc)) from None
        if size and not 20 <= int(size) <= 180:
            raise PromptError("Set the decoration size between 20 and 180.")
        return [dict(op="decorate", target=target, effect=effect.lower(), size=int(size or 100))]
    match = re.fullmatch(r"make (?:the )?(drips|spikes) (longer|shorter)", text, _FLAGS)
    if match:
        effect, direction = (s.lower() for s in match.groups())
        change = 25 if direction == "longer" else -25
        layers = [dict(d, size=max(20, min(180, d["size"] + change)))
                  for d in document.get("decorations", []) if d["effect"] == effect]
        if not layers:
            raise PromptError(f"Add {effect} first.")
        return layers
    return None


def plan(prompt: str, document: dict) -> list[dict]:
    """Return operations against a validated document snapshot, without mutating it."""
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 500:
        raise PromptError("Enter a prompt of 1–500 characters.")
    text = " ".join(prompt.split()).removesuffix(".")
    ornament = _ornament(text, document)
    if ornament:
        return ornament
    clauses = re.split(r" *, *(?:and )?| and ", text, flags=_FLAGS)
    preset = document.get("preset", "geometric")
    operations = []

    if match := _PRESET.fullmatch(clauses[0]):
        preset = match[1].lower()
        operations.append(_set("preset", preset))
        if match[2]:
            operations.append(_set("family", match[2]))
        clauses.pop(0)

    design = {**_DEFAULTS, **_PRESETS[preset], **document.get("design", {})}
    seen = {op["key"] for op in operations}
    for clause in clauses:
        op = _edit(clause, design)
        key = op["key"] if op["op"] == "set" else (op["glyph"], op["action"])
        if key in seen:
            raise PromptError("Give just one instruction per property in each prompt.")
        seen.add(key)
        operations.append(op)
    return operations
