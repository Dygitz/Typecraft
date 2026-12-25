"""Real outline rendering and local review with no network or keychain access."""

import base64
import html
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from test_proof import BRIEF, GLYPHS, HAS_ENGINE, reply
from typecraft import provider, review
from typecraft.vector import compile_vector

CLOUD = {"kind": "cloud", "endpoint": "https://example.org/v1/chat/completions", "model": "vision"}
FIX = GLYPHS["B"] | {"advance": 700, "reason": "Give the lower bowl more space."}
REPLY = {"fixes": {"B": FIX}}


@unittest.skipUnless(HAS_ENGINE, "Follow docs/compiler.md for font dependencies")
class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.proof = self.folder / "private"
        self.proof.mkdir()
        self.output = self.folder / "review"
        self.source = {"family": "Private Family", "glyphs": GLYPHS}
        self.brief = BRIEF | {"terminals": "<script>alert(1)</script>"}
        (self.proof / "source.json").write_text(json.dumps(self.source))
        (self.proof / "brief.json").write_text(json.dumps(self.brief))
        (self.proof / "locks.json").write_text('["O"]')
        (self.proof / "specimen.png").write_bytes(b"Untrusted old file")
        self.post = self.enterContext(patch.object(provider, "_post", return_value=reply(REPLY)))
        self.key = self.enterContext(patch.object(provider, "_key", return_value="secret-key"))
        self.enterContext(patch("typecraft.provider.time.sleep"))
        self.confirm = Mock(return_value=True)

    def run_review(self, **overrides):
        options = {"output": self.output, "sample": "BOO", "targets": "B",
                   "config": CLOUD, "confirm": self.confirm}
        return review.review_proof(self.proof, **(options | overrides))

    def test_explicit_review_and_approval_match_uploaded_data(self):
        def decide(step, page):
            packet = page.read_text()
            self.assertNotIn("<script>", packet)
            if step == "SEND":
                self.key.assert_not_called()
                self.post.assert_not_called()
                self.assertIn(CLOUD["endpoint"], packet)
                self.assertIn("&lt;script&gt;", packet)
            else:
                self.assertEqual(step, "ACCEPT")
                self.assertIn(FIX["reason"], packet)
                self.assertEqual(packet.count("data:image/png;base64,"), 2)
                self.assertFalse((self.output / "accepted").exists())
            return True

        self.confirm.side_effect = decide
        self.assertEqual(self.run_review(), "accepted")
        self.assertEqual(self.confirm.call_count, 2)
        self.post.assert_called_once()
        _, raw, headers = self.post.call_args.args
        self.assertEqual(headers["Authorization"], "Bearer secret-key")
        first, second = json.loads(raw)["messages"]
        text, image = second["content"]
        context = json.loads(text["text"])
        self.assertEqual(context["targets"], {"B": GLYPHS["B"]})
        self.assertEqual(context["sample"], "BOO")
        self.assertEqual(context["brief"], {k: v for k, v in self.brief.items() if k not in ("concept", "version")})
        png = (self.output / "before.png").read_bytes()
        url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        self.assertEqual(image, {"type": "image_url", "image_url": {"url": url}})
        packet = html.unescape((self.output / "review.html").read_text())
        self.assertIn(url, packet)
        self.assertIn(first["content"], packet)
        self.assertIn(json.dumps(context, indent=2), packet)
        for private in ("Private Family", "secret-key", BRIEF["concept"], GLYPHS["O"]["path"]):
            self.assertNotIn(private, packet)
            self.assertNotIn(private.encode(), raw)
        accepted = self.output / "accepted"
        updated = json.loads((accepted / "source.json").read_bytes())
        self.assertEqual(updated["glyphs"]["O"], GLYPHS["O"])
        self.assertEqual(updated["glyphs"]["B"], GLYPHS["B"] | {"advance": 700})
        self.assertEqual(json.loads((accepted / "locks.json").read_bytes()), ["O"])
        self.assertEqual((accepted / "proof.ttf").read_bytes(), compile_vector(updated))
        self.assertNotEqual(png, (accepted / "specimen.png").read_bytes())
        self.assertEqual(json.loads((self.proof / "source.json").read_bytes()), self.source)

    def test_offline_cli_and_manual_review(self):
        args = ["--proof", str(self.proof), "--sample", "BOO", "--targets", "B",
                "--output", str(self.output)]
        with redirect_stdout(io.StringIO()), patch("builtins.input") as ask:
            review.main(args)
            ask.assert_not_called()
        self.assertTrue((self.output / "before.png").is_file())
        self.assertIn("issues", json.loads((self.output / "before.json").read_bytes()))
        manual = self.folder / "fixes.json"
        manual.write_text(json.dumps(REPLY))
        (self.proof / "locks.json").unlink()
        output = self.folder / "manual"
        self.assertEqual(self.run_review(output=output, config=None, manual=manual, locked="O"), "accepted")
        self.confirm.assert_called_once_with("ACCEPT", output / "compare.html")
        self.assertEqual(json.loads((output / "accepted/locks.json").read_bytes()), ["O"])
        self.key.assert_not_called()
        self.post.assert_not_called()

    def test_negative_or_absent_approval(self):
        self.assertEqual(self.run_review(confirm=None), "declined")
        self.post.assert_not_called()
        self.key.assert_not_called()
        output = self.folder / "other"
        self.confirm.side_effect = [True, False]
        self.assertEqual(self.run_review(output=output), "rejected")
        self.assertTrue((output / "compare.html").is_file())
        self.assertFalse((output / "accepted").exists())
        self.post.assert_called_once()

    def test_preflight_locks_and_target_limits(self):
        for options in [{"targets": "O"}, {"locked": "B"}, {"targets": "BB"},
                        {"sample": "OO"}, {"targets": "BOCA"}, {"targets": ""}]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.run_review(**options)
        for bad in ('"O"', '["O","O"]', '["Y"]', '[{}]'):
            (self.proof / "locks.json").write_text(bad)
            with self.assertRaises(ValueError):
                self.run_review()
        self.post.assert_not_called()

    def test_invalid_protected_and_regressing_fixes(self):
        for i, fixes in enumerate([
            {"O": FIX}, {"B": FIX, "X": FIX}, {"B": FIX | {"advance": 25}},
            {"B": FIX | {"reason": ""}}, {"B": FIX | {"reason": "bad\nreason"}},
            {"B": FIX | {"path": "M40 0 Z"}}, {"B": FIX | {"raw": "private"}},
            {"B": FIX | {"advance": GLYPHS["B"]["advance"]}},
        ]):
            output = self.folder / str(i)
            self.post.return_value = reply({"fixes": fixes})
            with self.subTest(i=i), self.assertRaises(ValueError) as error:
                self.run_review(output=output)
            if i == 2:
                self.assertIn("New specimen issues", str(error.exception))
            self.assertFalse((output / "accepted").exists())
            self.assertFalse((output / "compare.html").exists())
        self.assertTrue(all(call.args[0] == "SEND" for call in self.confirm.call_args_list))

    def test_changed_locks_discard_late_response(self):
        def change(*_):
            (self.proof / "locks.json").write_text('["B","O"]')
            return reply(REPLY)

        self.post.side_effect = change
        with self.assertRaisesRegex(ValueError, "changed"):
            self.run_review()
        self.assertFalse((self.output / "accepted").exists())

    def test_edited_preview_or_changed_source_blocks_approval(self):
        for stage in ("SEND", "ACCEPT"):
            def change(step, page):
                if step == stage:
                    target = page if stage == "SEND" else self.proof / "source.json"
                    target.write_bytes(b"edited")
                return True

            output = self.folder / stage
            with self.assertRaisesRegex(ValueError, "changed"):
                self.run_review(output=output, confirm=change)
            self.assertFalse((output / "accepted").exists())
        self.post.assert_called_once()

    def test_retry_budget_and_late_cancellation(self):
        self.post.side_effect = [(503, b""), (429, b"")]
        with self.assertRaisesRegex(provider.ProviderError, "429"):
            self.run_review()
        self.assertEqual(self.post.call_count, 2)
        self.post.side_effect = [reply(REPLY)]
        output = self.folder / "other"
        with self.assertRaisesRegex(provider.ProviderError, "cancelled"):
            self.run_review(output=output, cancelled=lambda: self.post.call_count == 3)
        self.assertFalse((output / "accepted").exists())

    def test_no_fixes_stops_immediately(self):
        self.post.return_value = reply({"fixes": {}})
        self.assertEqual(self.run_review(), "unchanged")
        self.confirm.assert_called_once_with("SEND", self.output / "review.html")
        self.post.assert_called_once()
