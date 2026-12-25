"""Exercise the two model turns with canned replies and real font binaries."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from typecraft import proof, provider
from typecraft.vector import compile_vector

CONFIG = {"kind": "local", "endpoint": "http://127.0.0.1:11434/v1/chat/completions", "model": "fake"}
PROMPT = "Spooky candy shop"
BRIEF = {
    "version": 1, "concept": "Melting candy letters for a sign",
    "metrics": {"cap_height": 700, "x_height": 490, "ascender": 750, "descender": -200,
                "stem": 140, "advance": 620, "sidebearing": 40, "slant": 0},
    "strokes": "Heavy curves", "terminals": "Bulbous ends",
    "counters": "Narrow ovals", "motifs": ["Drips below the baseline"],
    "constraints": ["Repeat the round bowls in B and O."],
}
GLYPHS = {
    "B": {"advance": 610, "path": (
        "M40 0 L40 700 L290 700 C590 700 620 450 445 370 "
        "C640 310 590 0 350 0 Q308 0 308 -85 C308 -175 223 -175 223 -85 "
        "Q223 0 175 0 Z M205 415 L250 415 C420 415 420 570 250 570 L205 570 Z "
        "M205 130 L265 130 C450 130 450 290 265 290 L205 290 Z")},
    "O": {"advance": 640, "path": (
        "M40 350 C40 825 600 825 600 350 Q600 110 425 20 "
        "C374 -5 440 -115 360 -115 C300 -115 346 -5 286 -5 Q40 0 40 350 Z "
        "M210 350 C210 630 430 630 430 350 C430 65 210 65 210 350 Z")},
}


def reply(payload):
    choice = {"finish_reason": "stop", "message": {"content": json.dumps(payload)}}
    return 200, json.dumps({"choices": [choice]}).encode()


HAS_ENGINE = all(find_spec(n) for n in ("fontcel", "fontTools", "PIL", "uharfbuzz", "pathops"))


@unittest.skipUnless(HAS_ENGINE, "Follow docs/compiler.md for font dependencies")
class ProofTests(unittest.TestCase):
    def setUp(self):
        self.output = Path(self.enterContext(tempfile.TemporaryDirectory())) / "private"
        self.post = self.enterContext(patch.object(provider, "_post"))
        self.post.side_effect = [reply(BRIEF), reply({"glyphs": GLYPHS})]
        self.enterContext(patch("typecraft.provider.time.sleep"))

    def run_proof(self, **options):
        args = {"family": "Night Candy", "sample": "BOO", "output": self.output} | options
        return proof.generate_proof(PROMPT, CONFIG, **args)

    def test_cli_real_subset_round_trip_and_minimal_transmission(self):
        from fontTools.ttLib import TTFont
        from PIL import Image

        with redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
            proof.main(["--kind", "local", "--model", CONFIG["model"], "--endpoint", CONFIG["endpoint"],
                        "--prompt", PROMPT, "--family", "Night Candy", "--sample", "BOO BOO",
                        "--output", str(self.output)])
        self.assertIn("BO plus space", stdout.getvalue())
        self.assertIn("four HTTP attempts", stderr.getvalue())
        first, second = [json.loads(json.loads(call.args[1])["messages"][1]["content"])
                         for call in self.post.call_args_list]
        self.assertEqual(first, {"prompt": PROMPT})
        self.assertEqual(second, {"prompt": PROMPT, "brief": BRIEF, "letters": "BO"})
        self.assertEqual({p.name for p in self.output.iterdir()},
                         {"source.json", "brief.json", "report.json", "proof.ttf", "specimen.png"})
        source = json.loads((self.output / "source.json").read_bytes())
        self.assertEqual(source, {"family": "Night Candy", "glyphs": GLYPHS})
        self.assertEqual(json.loads((self.output / "brief.json").read_bytes()), BRIEF)
        ttf = (self.output / "proof.ttf").read_bytes()
        self.assertEqual(compile_vector(source), ttf)
        with TTFont(io.BytesIO(ttf)) as font:
            self.assertEqual(set(font.getBestCmap()), set(map(ord, " BO")))
        report = json.loads((self.output / "report.json").read_bytes())
        self.assertEqual(report["sample"], "BOO BOO")
        self.assertEqual(report["letters"], "BO")
        self.assertEqual(report["issues"], [])
        self.assertEqual(len(report["glyphs"]), 7)
        with Image.open(self.output / "specimen.png") as image:
            self.assertEqual(image.size, (report["width"], report["height"]))
            self.assertEqual(image.getextrema(), (0, 255))

    def test_preflight_prevents_billed_requests_and_overwrites(self):
        for sample in ("", " ", "Boo!", "123456789", "abcdefghi", "A" * 33):
            with self.subTest(sample=sample), self.assertRaises(ValueError):
                self.run_proof(sample=sample)
        with self.assertRaises(ValueError):
            self.run_proof(family="../outside")
        self.output.mkdir()
        original = self.output / "proof.ttf"
        original.write_bytes(b"previous")
        with self.assertRaises(FileExistsError):
            self.run_proof()
        self.assertEqual(original.read_bytes(), b"previous")
        self.post.assert_not_called()

    def test_missing_extra_wrong_case_or_malformed_letters_leave_no_output(self):
        for glyphs in (None, [], {"B": GLYPHS["B"]}, GLYPHS | {"Z": GLYPHS["O"]},
                       {"B": GLYPHS["B"], "o": GLYPHS["O"]},
                       GLYPHS | {"O": {"path": "M0 0 Z", "advance": 500}}):
            self.post.side_effect = [reply(BRIEF), reply({"glyphs": glyphs})]
            with self.subTest(glyphs=glyphs), self.assertRaises(ValueError):
                self.run_proof()
            self.assertFalse(self.output.exists())

    def test_retry_limit_and_cancellation(self):
        self.post.side_effect = [(503, b""), reply(BRIEF), (429, b""), (503, b"")]
        with self.assertRaisesRegex(provider.ProviderError, "503"):
            self.run_proof()
        self.assertEqual(self.post.call_count, 4)
        self.assertFalse(self.output.exists())
        self.post.reset_mock()
        self.post.side_effect = [reply(BRIEF), reply({"glyphs": GLYPHS})]
        with self.assertRaisesRegex(provider.ProviderError, "cancelled"):
            self.run_proof(cancelled=lambda: self.post.call_count == 2)
        self.assertFalse(self.output.exists())

    def test_failed_write_removes_incomplete_proof(self):
        original = Path.open

        def fail_png(path, *args, **kwargs):
            if path.name == "specimen.png":
                raise OSError("disk full")
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", fail_png), self.assertRaisesRegex(OSError, "disk full"):
            self.run_proof()
        self.assertFalse(self.output.exists())
