import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError

from typecraft.document import Document, History, PRESETS, StaleRevision


def setting(key, value):
    return {"op": "set", "key": key, "value": value}


def tilt(glyph="R", angle=12):
    return {"op": "glyph", "glyph": glyph, "action": "slant", "value": angle}


class DocumentTest(unittest.TestCase):
    def test_global_edits_preserve_relative_changes_in_order(self):
        advance = {"op": "glyph", "glyph": "R", "action": "advance", "value": 45}
        first = Document("Orbit").apply([tilt(), advance, tilt("r", -10)])
        next_doc = first.apply([
            setting("family", "2 Orbits"), setting("preset", "humanist"),
            setting("width", .86), setting("a", "double"),
        ])
        self.assertEqual(first.family, "Orbit")
        self.assertFalse(first.design)
        self.assertEqual(next_doc.to_dict(), {
            "family": "2 Orbits",
            "preset": "humanist",
            "design": {"width": .86, "a": "double"},
            "overrides": [
                {"glyph": "R", "op": "slant", "value": 12},
                {"glyph": "R", "op": "advance", "value": 45},
                {"glyph": "r", "op": "slant", "value": -10},
            ],
        })
        self.assertEqual(next_doc, Document.from_dict(json.loads(json.dumps(next_doc.to_dict()))))

    def test_document_does_not_share_mutable_state(self):
        expected = Document("Orbit").apply([tilt(), setting("width", 1.1)])
        source = expected.to_dict()
        doc = Document.from_dict(source)
        for data in [source, doc.to_dict()]:
            data["design"]["width"] = .92
            data["overrides"][0]["glyph"] = "A"
        self.assertEqual(doc, expected)
        with self.assertRaises(FrozenInstanceError):
            doc.preset = "slab"
        with self.assertRaises(TypeError):
            doc.design["stem"] = 80
        with self.assertRaises(TypeError):
            doc.overrides[0]["glyph"] = "A"

    def test_supported_parameters_include_range_endpoints(self):
        low = dict(stem=40, width=.7, soften=0, spacing=.7, roundness=.5, contrast=0, slant=0, a="single")
        high = dict(stem=130, width=1.3, soften=.32, spacing=1.4, roundness=.78, contrast=.55, slant=15, a="double")
        self.assertEqual(len(PRESETS), 8)
        for preset in PRESETS:
            doc = Document("A" * 48, preset, low)
            changed = doc.apply([setting(k, v) for k, v in high.items()])
            self.assertEqual(changed.design, high)

    def test_reject_malformed_documents(self):
        for obj in [
            None, {}, {"family": None}, {"family": "../path"}, {"family": "A "},
            {"family": "A" * 49}, {"family": "A", "preset": "unknown"},
            {"family": "A", "design": {"preset": "slab"}},
            {"family": "A", "design": {"width": 1.31}},
            {"family": "A", "design": []}, {"family": "A", "overrides": {}},
            {"family": "A", "overrides": [tilt()]}, {"family": "A", "glyphs": "unsafe.py"},
        ]:
            with self.subTest(data=obj), self.assertRaises(ValueError):
                Document.from_dict(obj)

    def test_reject_invalid_operations_even_if_overwritten(self):
        doc = Document("Orbit")
        for bad in [
            None, {}, {"op": "script"}, {**tilt(), "extra": "ignored"},
            setting("family", "bad/name"), setting("preset", []), setting("spacing", True),
            setting("width", float("nan")), setting("width", float("inf")),
            setting("width", "1.0"), setting("stem", 39), setting("slant", 16),
            setting("a", "A"), setting("unknown", 1), setting([], 0),
            tilt("Æ"), tilt("AB"), tilt("A", 31), tilt("x", False),
            {**tilt(), "action": "script"}, {**tilt(), "action": "advance", "value": -201},
        ]:
            with self.subTest(operation=bad), self.assertRaises(ValueError):
                doc.apply([bad, setting("width", 1)])

    def test_override_limit_applies_across_batches(self):
        doc = Document("Orbit").apply([tilt()] * 256)
        with self.assertRaises(ValueError):
            doc.apply([tilt()])


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.history = History(Document("Orbit"))

    def test_atomic_failure_and_noop_preserve_redo(self):
        h = self.history
        before = h.apply([tilt(), setting("width", 1.2)], expected_revision=0)
        self.assertEqual(h.undo(expected_revision=1), h.at(0))
        with self.assertRaises(ValueError):
            h.apply([setting("width", 1), tilt("AA")], expected_revision=2)
        h.apply([setting("preset", "geometric")], expected_revision=2)
        self.assertEqual(h.revision, 2)
        self.assertEqual(h.current, h.at(0))
        self.assertEqual(h.redo(expected_revision=2), before)

    def test_undo_does_not_resurrect_an_old_write_token(self):
        h = self.history
        h.apply([tilt()], expected_revision=0)
        h.undo(expected_revision=1)
        for call in (lambda **kw: h.apply([tilt()], **kw), h.redo, h.undo):
            with self.assertRaises(StaleRevision):
                call(expected_revision=0)
        self.assertEqual(h.revision, 2)

    def test_divergence_preserves_exportable_snapshots(self):
        h = self.history
        old = h.apply([tilt()], expected_revision=0)
        h.undo(expected_revision=1)
        h.apply([setting("width", .9)], expected_revision=2)
        with self.assertRaises(ValueError):
            h.redo(expected_revision=3)
        self.assertEqual(h.at(1), old)
        self.assertFalse(h.current.overrides)
        for revision in (-1, True, 4):
            with self.assertRaises(ValueError):
                h.at(revision)

    def test_writers_use_compare_and_swap(self):
        def write(width):
            try:
                self.history.apply([setting("width", width)], expected_revision=0)
            except StaleRevision:
                return False
            return True

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(write, [.95, 1.15]), [True, False])
        self.assertEqual(self.history.revision, 1)


if __name__ == "__main__":
    unittest.main()
