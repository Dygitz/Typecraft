"""Real TTFs with scripted provider responses. No live services or keys."""

import io
import json
import string
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from typecraft import expand, provider
from typecraft.vector import compile_vector

CONFIG = {"kind": "local", "endpoint": "http://127.0.0.1:11434/v1/chat/completions", "model": "fake"}
BRIEF = {
    "version": 1, "concept": "Art deco hotel", "counters": "Narrow",
    "strokes": "Monoline", "terminals": "Flat", "motifs": [], "constraints": ["Keep bowls round."],
    "metrics": {"cap_height": 700, "x_height": 500, "ascender": 750, "descender": -200,
                "stem": 100, "advance": 600, "sidebearing": 40, "slant": 0},
}
BAR = {"advance": 600, "path": "M40 0 L140 0 L140 700 L40 700 Z"}
ROUND = {"advance": 600, "path": (
    "M40 350 C40 830 560 830 560 350 C560 -130 40 -130 40 350 Z "
    "M140 350 C140 690 460 690 460 350 C460 10 140 10 140 350 Z")}
SOURCE = {"family": "Private Project", "glyphs": {"O": ROUND, "H": BAR}}


def read(folder, name):
    return json.loads((folder / name).read_bytes())


def reply(glyphs):
    choice = {"message": {"content": json.dumps({"glyphs": glyphs})}}
    return 200, json.dumps({"choices": [choice]}).encode()


HAS_ENGINE = all(find_spec(name) for name in ("fontcel", "fontTools", "PIL", "pathops"))


@unittest.skipUnless(HAS_ENGINE, "Follow docs/compiler.md for font dependencies")
class ExpansionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.seed = self.root / "approved"
        self.seed.mkdir()
        for name, data in [("brief.json", BRIEF), ("source.json", SOURCE), ("locks.json", ["O"])]:
            (self.seed / name).write_text(json.dumps(data))
        self.out = self.root / "first"
        self.requests = []

        def generate(url, body, headers):
            context = json.loads(json.loads(body)["messages"][1]["content"])
            self.requests.append(context)
            return reply(dict.fromkeys(context["letters"], BAR))

        self.post = self.enterContext(patch.object(provider, "_post", side_effect=generate))

    def test_complete_font_exact_coverage_and_references(self):
        from fontTools.ttLib import TTFont

        progress = []
        result = expand.expand_proof(self.seed, CONFIG, output=self.out,
                                     max_batches=24, progress=progress.append)
        expected = string.ascii_uppercase + string.ascii_lowercase + string.digits + string.punctuation
        self.assertEqual((result["covered"], result["missing"], result["batches"]), (expected, "", 23))
        self.assertEqual([len(s["covered"]) for s in progress], list(range(2, 95, 4)))
        self.assertEqual("".join(c["letters"] for c in self.requests),
                         "".join(char for char in expected if char not in "HO"))
        for request in self.requests:
            self.assertEqual(set(request), {"prompt", "letters", "brief", "references"})
            self.assertEqual(request["brief"], BRIEF)
            self.assertEqual(request["references"], SOURCE["glyphs"])
            self.assertLessEqual(len(request["letters"]), 4)
        source = read(self.out, "source.json")
        for char in "HO":
            self.assertEqual(source["glyphs"][char], SOURCE["glyphs"][char])
        self.assertEqual(read(self.out, "brief.json"), BRIEF)
        self.assertEqual(read(self.out, "locks.json"), ["O"])
        self.assertEqual(read(self.out, "report.json"), result)
        self.assertEqual(read(self.seed, "source.json"), SOURCE)
        with TTFont(self.out / "proof.ttf") as font:
            self.assertEqual(set(font.getBestCmap()), set(range(32, 127)))
        self.post.reset_mock()
        expand.expand_proof(self.seed, None, output=self.root / "complete", resume=self.out)
        self.post.assert_not_called()

    def test_interrupt_resume_and_offline_cli_export(self):
        with self.assertRaisesRegex(provider.ProviderError, "cancelled"):
            expand.expand_proof(self.seed, CONFIG, output=self.out, max_batches=3,
                                cancelled=lambda: self.post.call_count == 2)
        state = read(self.out, "checkpoint.json")
        self.assertEqual(set(state["generated"]), set("ABCD"))
        self.assertTrue(state["missing"].startswith("EFGI"))
        restored = self.root / "offline"
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as status:
            expand.main(["--proof", str(self.seed), "--resume", str(self.out),
                         "--output", str(restored), "--max-batches", "0"])
        self.assertIn("6/94", status.getvalue())
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual((restored / "proof.ttf").read_bytes(), compile_vector(read(restored, "source.json")))
        continued = self.root / "continued"
        report = expand.expand_proof(self.seed, CONFIG, resume=self.out, output=continued)
        self.assertEqual(self.requests[-1]["letters"], "EFGI")
        self.assertEqual(len(report["covered"]), 10)
        self.assertEqual(read(self.out, "checkpoint.json"), state)
        self.assertEqual(read(continued, "locks.json"), ["O"])

    def test_reject_replacement_partial_or_bad_geometry_without_losing_progress(self):
        first = reply(dict.fromkeys("ABCD", BAR))
        for i, invalid in enumerate([
            dict.fromkeys("EFGIO", BAR), dict.fromkeys("EFG", BAR),
            dict.fromkeys("EFGI", BAR) | {"I": {"path": "invalid", "advance": 600}},
        ]):
            self.post.side_effect = [first, reply(invalid)]
            output = self.root / str(i)
            with self.assertRaises(ValueError):
                expand.expand_proof(self.seed, CONFIG, output=output, max_batches=2)
            self.assertEqual(set(read(output, "checkpoint.json")["generated"]), set("ABCD"))
            self.assertFalse((output / "proof.ttf").exists())

    def test_reject_bad_or_mismatched_inputs_before_sending(self):
        expand.expand_proof(self.seed, None, output=self.out, max_batches=0)
        state = read(self.out, "checkpoint.json")
        for delta in [
            {"brief": BRIEF | {"concept": "Other"}}, {"version": True},
            {"generated": {"H": ROUND}}, {"generated": {"A": BAR}, "missing": state["missing"][1:]},
            {"locks": []}, {"unknown": 0}, {"missing": ""},
        ]:
            (self.out / "checkpoint.json").write_text(json.dumps(state | delta))
            with self.assertRaises(ValueError):
                expand.expand_proof(self.seed, CONFIG, output=self.root / "never", resume=self.out)
        with self.assertRaises(FileExistsError):
            expand.expand_proof(self.seed, CONFIG, output=self.out)
        for count in (True, 25, -1):
            with self.assertRaises(ValueError):
                expand.expand_proof(self.seed, CONFIG, output=self.out, max_batches=count)
        for locks in (["H", "H"], ["a"], {}, ["HO"]):
            (self.seed / "locks.json").write_text(json.dumps(locks))
            with self.assertRaises(ValueError):
                expand.expand_proof(self.seed, CONFIG, output=self.out)
        self.post.assert_not_called()

    def test_failed_checkpoint_write_preserves_committed_state(self):
        with patch("typecraft.expand.os.fsync", side_effect=[None, OSError("disk full")]):
            with self.assertRaisesRegex(OSError, "disk full"):
                expand.expand_proof(self.seed, CONFIG, output=self.out)
        self.assertEqual(read(self.out, "checkpoint.json")["generated"], {})
        self.assertEqual(list(self.out.iterdir()), [self.out / "checkpoint.json"])

    def test_report_real_shape_and_proportion_outliers(self):
        (self.seed / "locks.json").unlink()
        self.post.side_effect = [reply({
            "A": BAR | {"advance": 1800}, "B": BAR | {"path": BAR["path"].replace("140", "340")},
            "C": BAR | {"path": BAR["path"].replace("700", "756")},
            "D": BAR | {"path": BAR["path"].replace("700", "250")},
        })]
        result = expand.expand_proof(self.seed, CONFIG, output=self.out)
        warnings = {(issue["character"], issue["code"]) for issue in result["issues"]}
        self.assertTrue({("A", "advance"), ("B", "stem"), ("C", "curves"),
                         ("C", "overshoot"), ("D", "cap_height")} <= warnings)
        self.assertEqual(read(self.out, "locks.json"), [])
