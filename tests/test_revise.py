import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from typecraft import project, provider, revise
from typecraft.document import Document, History, StaleRevision
from typecraft.vector_history import VectorHistory
from typecraft.vector import compile_vector

BRIEF = {
    "version": 1, "concept": "Paper cutouts", "strokes": "Solid",
    "terminals": "Square", "counters": "Large", "motifs": [],
    "constraints": ["Align the cap tops."],
    "metrics": {"cap_height": 700, "x_height": 480, "ascender": 720, "descender": -220,
                "stem": 100, "advance": 600, "sidebearing": 40, "slant": 0},
}
SOURCE = {"family": "Paper", "glyphs": {
    "I": {"advance": 180, "path": "M40 0 L40 700 L140 700 L140 0 Z"},
    "l": {"advance": 180, "path": "M40 0 L40 720 L140 720 L140 0 Z"},
}}
SOFT = {"advance": 200, "path": "M40 0 L40 660 Q40 780 160 660 L160 0 Z"}
ANSWER = {"glyphs": {"l": SOFT}}
PROMPT = "Keep the capitals and soften the lowercase"
CONFIG = {"kind": "local", "endpoint": "http://localhost:11434/v1/chat/completions", "model": "local"}


def archive(obj):
    data = io.BytesIO()
    with ZipFile(data, "w") as z:
        z.writestr("manifest.json", json.dumps(obj))
    return data.getvalue()


def manifest(data):
    with ZipFile(io.BytesIO(data)) as z:
        return json.loads(z.read("manifest.json"))


class Compatibility(unittest.TestCase):
    def test_legacy_vector_dispatch_and_future_versions(self):
        base = manifest(project.dumps(History(Document("Paper"))))
        for version in (1, 2, 3):
            h = project.loads(archive(base | {"version": version}), allow_generated=True)
            self.assertEqual(h.current.family, "Paper")
        with self.assertRaisesRegex(ValueError, "typecraft.revise"):
            project.loads(archive({"version": 4}))
        for version in (4, 5):
            with self.assertRaises(ValueError):
                project.loads(archive(base | {"version": version}), allow_generated=True)


@unittest.skipUnless(find_spec("fontcel") and find_spec("pathops"), "See docs/compiler.md")
class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "sample.typecraft"
        self.h = VectorHistory(SOURCE, BRIEF, ["I"])
        self.post = self.enterContext(patch.object(provider, "_post"))
        self.post.return_value = (200, json.dumps({"private": "RAW RESPONSE",
            "choices": [{"message": {"content": json.dumps(ANSWER)}}]}).encode())
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))

    def test_offline_replay_export_and_private_prompts(self):
        cloud = dict(kind="cloud", model="private-model",
                     endpoint="https://private.example/chat/completions")
        with patch.object(provider, "_key", return_value="MY-SECRET"):
            self.h.edit("l", PROMPT, cloud, expected_revision=0)
        user = json.loads(self.post.call_args.args[1])["messages"][1]
        self.assertEqual(json.loads(user["content"]), {
            "letters": "l", "prompt": PROMPT, "brief": BRIEF, "current": {"l": SOURCE["glyphs"]["l"]}})
        self.post.side_effect = AssertionError("unexpected provider request")
        self.assertEqual(self.h.source["glyphs"], {"I": SOURCE["glyphs"]["I"], "l": SOFT})
        approved = compile_vector(self.h.source)
        self.h.undo(expected_revision=1)
        self.assertEqual(self.h.source, SOURCE)
        saved = project.dumps(self.h)
        self.assertNotIn(PROMPT, str(manifest(saved)))
        chat = manifest(project.dumps(self.h, include_chat=True))
        self.assertIn(PROMPT, str(chat))
        for secret in ("MY-SECRET", "RAW RESPONSE", "private-model", "private.example"):
            self.assertNotIn(secret, str(chat))
        reopened = project.loads(saved, allow_generated=True)
        reopened.redo(expected_revision=2)
        self.assertEqual(reopened.revision, 3)
        self.assertEqual(reopened.locks, {"I"})
        self.assertEqual(reopened.brief, BRIEF)
        reopened.source["glyphs"].clear()
        reopened.snapshot()["events"].clear()
        self.assertEqual(compile_vector(reopened.source), approved)
        self.assertEqual(self.post.call_count, 1)

    def test_locks_stale_results_and_branching(self):
        with self.assertRaises(ValueError):
            self.h.edit("I", PROMPT, CONFIG, expected_revision=0)
        self.post.assert_not_called()

        def late(*args):
            self.h.set_locks([], expected_revision=0)
            self.h.undo(expected_revision=1)
            return self.post.return_value

        self.post.side_effect = late
        with self.assertRaises(StaleRevision):
            self.h.edit("l", PROMPT, CONFIG, expected_revision=0)
        self.assertEqual(self.h.source, SOURCE)
        self.assertEqual(self.h.locks, {"I"})
        self.post.side_effect = None
        self.h.edit("l", PROMPT, CONFIG, expected_revision=2)
        with self.assertRaises(ValueError):
            self.h.redo(expected_revision=3)

    def test_reject_wrong_target_bad_batch_cancellation_and_unknown_fields(self):
        h = VectorHistory(SOURCE, BRIEF)
        for answer in [
            {"glyphs": {"I": SOFT}}, ANSWER | {"private": "leak"},
            {"glyphs": {"l": SOFT, "I": SOFT | {"path": "M0 0 Z"}}},
        ]:
            with patch.object(provider, "_complete", return_value=answer), self.assertRaises(ValueError):
                h.edit("Il" if "l" in answer["glyphs"] else "l", PROMPT, CONFIG, expected_revision=0)
        with self.assertRaisesRegex(ValueError, "cancelled"):
            h.edit("l", PROMPT, CONFIG, expected_revision=0, cancelled=lambda: self.post.called)
        self.assertEqual(h.revision, 0)
        self.assertEqual(h.source, SOURCE)

    def test_replay_validates_historical_edits_and_count(self):
        obj = manifest(project.dumps(self.h))
        for event in [{"glyphs": {"I": SOFT}}, {"locks": ["I", "I"]}, {"locks": ["Z"]},
                      {"glyphs": {"l": SOFT | {"advance": True}}},
                      {"glyphs": {"l": SOFT | {"path": "M0 0 Z"}}},
                      {"action": "undo"}, ANSWER | {"provider": CONFIG}]:
            with self.subTest(event=event), self.assertRaises(ValueError):
                project.loads(archive(obj | {"events": [event], "revision": 1}), allow_generated=True)
        with self.assertRaises(ValueError):
            project.loads(archive(obj | {"revision": True}), allow_generated=True)

    def test_cli_round_trip_and_followup_context(self):
        start = self.root / "start"
        revise.export(self.h, start)
        path = str(self.path)
        revise.main(["new", str(start), path])
        revise.main(["unlock", path, "I"])
        revise.main(["lock", path, "I"])
        for prompt in (PROMPT, "Now make that wider"):
            if self.post.called:
                widened = {"glyphs": {"l": SOFT | {"advance": 230}}}
                self.post.return_value = (200, json.dumps({"choices": [
                    {"message": {"content": json.dumps(widened)}}]}).encode())
            revise.main(["edit", path, "l", "--prompt", prompt, "--kind", "local",
                         "--endpoint", CONFIG["endpoint"], "--model", "local", "--include-prompts"])
        user = json.loads(self.post.call_args.args[1])["messages"][1]
        self.assertEqual(json.loads(user["content"])["current"], {"l": SOFT})
        self.assertNotIn(PROMPT, user["content"])
        self.assertIn(PROMPT, str(manifest(self.path.read_bytes())))
        revise.main(["undo", path])
        self.assertNotIn(PROMPT, str(manifest(self.path.read_bytes())))
        revise.main(["redo", path])
        end = self.root / "end"
        revise.main(["export", path, str(end), "--proof"])
        self.assertEqual(revise.from_proof(end).locks, {"I"})
        expected = {"family": "Paper", "glyphs": SOURCE["glyphs"] | widened["glyphs"]}
        self.assertEqual((end / "proof.ttf").read_bytes(), compile_vector(expected))

    def test_apply_review_preserves_history_and_rejects_mismatches(self):
        project.save(self.path, self.h)
        folder = self.root / "review"
        revise.export(self.h, folder)
        candidate = SOURCE | {"glyphs": SOURCE["glyphs"] | ANSWER["glyphs"]}
        args = ["apply", str(self.path), str(folder), "l", "--revision", "0"]
        before = self.path.read_bytes()
        for source, brief, locks in [
            (candidate | {"family": "Other"}, BRIEF, ["I"]),
            (candidate, BRIEF | {"concept": "Other"}, ["I"]),
            (candidate, BRIEF, []),
            (candidate | {"glyphs": {"I": SOFT, "l": SOFT}}, BRIEF, ["I"]),
        ]:
            for name, value in [("source", source), ("brief", brief), ("locks", locks)]:
                (folder / (name + ".json")).write_text(json.dumps(value))
            with self.assertRaises(SystemExit):
                revise.main(args)
            self.assertEqual(self.path.read_bytes(), before)
        (folder / "source.json").write_text(json.dumps(candidate))
        revise.main(args)
        self.assertEqual(project.load(self.path, allow_generated=True).source, candidate)
        revise.main(["undo", str(self.path)])
        with self.assertRaises(SystemExit):  # Restored source, but a newer revision.
            revise.main(args)
        self.assertEqual(project.load(self.path, allow_generated=True).source, SOURCE)
        self.post.assert_not_called()

    def test_cli_stale_disk_and_cross_kind_overwrite(self):
        project.save(self.path, self.h)
        def late(*args):
            revise.main(["unlock", str(self.path), "I"])
            return self.post.return_value
        self.post.side_effect = late
        with self.assertRaises(SystemExit):
            revise.main(["edit", str(self.path), "l", "--prompt", PROMPT, "--kind", "local",
                         "--endpoint", CONFIG["endpoint"], "--model", "local"])
        loaded = project.load(self.path, allow_generated=True)
        self.assertFalse(loaded.locks)
        self.assertEqual(loaded.source, SOURCE)
        with self.assertRaises(ValueError):
            project.save(self.path, History(Document("Orbit")))
        legacy = self.root / "legacy.typecraft"
        project.save(legacy, History(Document("Orbit")))
        with self.assertRaises(ValueError):
            project.save(legacy, self.h)
