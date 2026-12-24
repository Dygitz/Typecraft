import io
import json
import os
import stat
import tempfile
import unittest
import warnings
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from typecraft import project
from typecraft.__main__ import Session, main
from typecraft.document import Document, History, StaleRevision
from typecraft.prompt import plan


def archive(*entries):
    data = io.BytesIO()
    with ZipFile(data, "w", ZIP_DEFLATED) as z:
        for name, content in entries:
            z.writestr(name, content)
    return data.getvalue()


def manifest(data):
    with ZipFile(io.BytesIO(data)) as z:
        return json.loads(z.read("manifest.json"))


def example():
    history = History(Document("Orbit"))
    for text in ["Tilt the R by 12 degrees", "Make it 10% wider"]:
        ops = plan(text, history.current.to_dict())
        history.apply(ops, expected_revision=history.revision, prompt=text)
    return history


class ProjectTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "Orbit.typecraft"

    def test_replay_preserves_branches_navigation_and_stale_checks(self):
        h = example()
        h.undo(expected_revision=2)
        saved = project.loads(project.dumps(h))
        self.assertTrue(saved.can_undo)
        self.assertTrue(saved.can_redo)
        self.assertEqual(saved.peek_redo(), h.at(2))
        self.assertEqual(saved.peek_undo(), h.at(0))
        saved.redo(expected_revision=3)
        saved.reset(expected_revision=4)
        self.assertEqual(saved.current, Document("Orbit"))
        saved.restore(1, expected_revision=5)
        with self.assertRaises(StaleRevision):
            saved.restore(0, expected_revision=5)
        saved.undo(expected_revision=6)
        saved.restore(2, expected_revision=7)
        again = project.loads(project.dumps(saved))
        self.assertFalse(again.can_redo)
        self.assertEqual(again.revision, 8)
        for i in range(9):
            self.assertEqual(again.at(i), saved.at(i))
        self.assertEqual(again.current.design["width"], 1.1)
        self.assertEqual(again.current.overrides[0]["glyph"], "R")

    def test_private_by_default_and_optional_chat(self):
        h = example()
        with patch.dict(os.environ, {"OPENAI_API_KEY": "PRIVATE_TOKEN", "HOME": str(self.root)}):
            data = project.dumps(h)
        self.assertNotIn("chat", manifest(data))
        self.assertNotIn("PRIVATE_TOKEN", str(manifest(data)))
        self.assertNotIn(str(self.root), str(manifest(data)))
        shared = project.loads(project.dumps(h, include_chat=True))
        self.assertEqual(shared.snapshot(include_chat=True), h.snapshot(include_chat=True))
        self.assertEqual(len(shared.snapshot(include_chat=True)["chat"]), 2)
        shared.apply([{"op": "set", "key": "width", "value": 1}],
                     expected_revision=2, prompt="Open /home/person/.env")
        with self.assertRaises(ValueError):
            project.dumps(shared, include_chat=True)

    def test_log_cannot_be_mutated_after_commit(self):
        h = History(Document("Orbit"))
        ops = plan("Use rounded", h.current.to_dict())
        h.apply(ops, expected_revision=0)
        ops[0]["value"] = "slab"
        h.snapshot()["events"][0]["operations"].clear()
        self.assertEqual(project.loads(project.dumps(h)).current.preset, "rounded")

    def test_archive_and_directory_are_interchangeable(self):
        saved = example()
        folder = self.root / "editable"
        project.save(self.path, saved)
        project.save(folder, saved, directory=True)
        self.assertEqual(manifest(self.path.read_bytes()), json.loads((folder / "manifest.json").read_bytes()))
        self.assertEqual(project.load(folder).current, project.load(self.path).current)
        saved.undo(expected_revision=2)
        project.save(folder, saved, directory=True)
        self.assertTrue(project.load(folder).can_redo)

    def test_atomic_failure_keeps_old_project_and_cleans_up(self):
        project.save(self.path, example())
        before = self.path.read_bytes()
        with patch("typecraft.project.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                project.save(self.path, History(Document("New")))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_newer_version_is_never_overwritten(self):
        future = manifest(project.dumps(example())) | {"version": project.VERSION + 1}
        data = archive(("manifest.json", json.dumps(future)))
        self.path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "version"):
            project.load(self.path)
        with self.assertRaises(ValueError):
            project.save(self.path, example())
        self.assertEqual(self.path.read_bytes(), data)

    def test_reject_invalid_events(self):
        obj = manifest(project.dumps(example()))
        for change in [
            {"revision": True}, {"revision": 1}, {"credentials": "secret"},
            {"engines": {"path": "/usr/local"}},
            {"revision": 1, "events": [{"action": "undo"}]},
            {"revision": 1, "events": [{"action": "restore", "revision": 99}]},
            {"revision": 1, "events": [{"action": "apply", "operations": [{"op": "run"}]}]},
            {"revision": 1, "events": [{"action": "reset"}]},
            {"chat": [{"revision": 1, "prompt": "Use rounded"}]},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                project.loads(archive(("manifest.json", json.dumps(obj | change))))

    def test_reject_unexpected_members_duplicates_symlinks_and_oversize(self):
        raw = json.dumps(manifest(project.dumps(example())))
        link = ZipInfo("manifest.json")
        link.external_attr = stat.S_IFLNK << 16
        for name in ("../manifest.json", "/manifest.json", r"..\manifest.json", link):
            with self.subTest(name=name), self.assertRaises(ValueError):
                project.loads(archive((name, raw)))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            duplicate = archive(("manifest.json", raw), ("manifest.json", raw))
        for data in [b"broken", duplicate, bytes(project.MAX_BYTES + 1),
                     archive(("manifest.json", raw + " " * project.MAX_BYTES))]:
            with self.assertRaises(ValueError):
                project.loads(data)

    @patch("typecraft.__main__.compile_font", return_value=b"proof")
    def test_cli_reopen_restore_and_continue(self, build):
        commands = ["Use rounded", f"/save {self.path}", "Use slab",
                    f"/open {self.path}", "/restore 0", "/undo", "Make it wider", "/quit"]
        output = io.StringIO()
        with patch("builtins.input", side_effect=commands), redirect_stdout(output):
            self.assertEqual(main([]), 0)
        self.assertIn("Saved revision 1", output.getvalue())
        self.assertEqual(build.call_count, 3)
        self.assertEqual(build.call_args.args[0]["preset"], "rounded")

    def test_failed_open_preserves_session(self):
        session = Session()
        session.history = example()
        self.path.write_bytes(b"bad data")
        with self.assertRaises(ValueError):
            session.open(self.path)
        self.assertEqual(session.history.current, example().current)
