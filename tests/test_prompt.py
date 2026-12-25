import unittest
from copy import deepcopy

from typecraft.prompt import PromptError, plan


class PromptTests(unittest.TestCase):
    def setUp(self):
        self.doc = {
            "family": "Sample",
            "preset": "geometric",
            "design": {},
            "overrides": [{"glyph": "A", "op": "advance", "value": 15}],
        }

    def test_dripping_capitals_only_adds_the_requested_decoration(self):
        expected = plan("Add drips to uppercase at 125", self.doc)
        for text in ("dripping capitals", "Dripping caps.", "Make the capitals drip"):
            self.assertEqual(plan(text, self.doc), expected)
        with self.assertRaises(PromptError):
            plan("dripping capitals but leave H alone", self.doc)

    def test_new_family(self):
        self.assertEqual(plan("Create a geometric font called Orbit", self.doc), [
            {"op": "set", "key": "preset", "value": "geometric"},
            {"op": "set", "key": "family", "value": "Orbit"},
        ])

    def test_repeat_resolves_against_current_design(self):
        initial = deepcopy(self.doc)
        ops = plan("Make it 15% wider and slightly heavier.", self.doc)
        self.assertEqual(self.doc, initial)
        self.assertEqual(ops, [
            {"op": "set", "key": "width", "value": 1.15},
            {"op": "set", "key": "stem", "value": 88.2},
        ])
        self.doc["design"] = {op["key"]: op["value"] for op in ops}
        self.assertEqual(plan("Make it wider", self.doc)[0]["value"], 1.265)
        self.assertEqual(plan("Make it lighter", self.doc)[0]["value"], 79.38)

    def test_preset_fallback_and_explicit_override(self):
        prompt = "Switch to condensed, make it wider and tighter spacing"
        ops = plan(prompt, self.doc)
        self.assertEqual([op["value"] for op in ops], ["condensed", 0.792, 1.08])
        self.doc["design"]["width"] = 1.1
        self.assertEqual(plan(prompt, self.doc)[1]["value"], 1.21)

    def test_incremental_letter_spacing(self):
        self.doc["design"]["spacing"] = 1.2
        self.assertEqual(plan("Increase the spacing slightly", self.doc)[0]["value"], 1.26)
        self.assertEqual(plan("Decrease letter spacing by 12%", self.doc)[0]["value"], 1.056)

    def test_glyph_edits_retain_case(self):
        self.assertEqual(plan("Tilt the R by 12 degrees and add 45 units after r", self.doc), [
            {"op": "glyph", "glyph": "R", "action": "slant", "value": 12},
            {"op": "glyph", "glyph": "r", "action": "advance", "value": 45},
        ])
        self.assertEqual(plan("Remove 20 units from R", self.doc)[0]["value"], -20)
        self.assertEqual(plan("Tilt r by -7°", self.doc)[0]["value"], -7)

    def test_absolute_edits(self):
        ops = plan("Rename it to Orbit Sans, set soften to .2, and make the lowercase a single-storey", self.doc)
        self.assertEqual([op["value"] for op in ops], ["Orbit Sans", 0.2, "single"])

    def test_reject_entire_batch(self):
        initial = deepcopy(self.doc)
        for prompt in (
            "", "a" * 501, "do not make it wider", "wider and narrower",
            "make it 50% wider", "tilt the R by 31 degrees", "add 201 units after a",
            "set width to 0", "make it wider and change the logo", "geometric or slab",
            "use rounded and use slab", "rename it to ../Orbit", "slant R by 0°",
            "wider and set width to 1", "draw a unicorn", "tilt R and S by 12 degrees",
        ):
            with self.subTest(prompt=prompt), self.assertRaises(PromptError):
                plan(prompt, self.doc)
        self.assertEqual(self.doc, initial)
