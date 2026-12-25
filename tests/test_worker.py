import base64
import io
import json
import queue
import subprocess
import sys
import threading
import unittest
from importlib.util import find_spec
from unittest.mock import patch

from typecraft.worker import Worker


def request(job, method, rev=0, **fields):
    return dict(id=job, projectId="studio", method=method, expectedRevision=rev, **fields)


def submit(worker, *args, **kwargs):
    events = queue.Queue()
    worker.submit(request(*args, **kwargs), events.put)
    return events


def terminal(events, timeout=5):
    while (event := events.get(timeout=timeout))["type"] == "progress":
        pass
    return event


class WorkerTests(unittest.TestCase):
    def worker(self, compiler=lambda doc, fmt: fmt.encode()):
        worker = Worker(compiler=compiler)
        self.addCleanup(worker.close)
        return worker

    def test_revision_and_validation(self):
        worker = self.worker()
        state = terminal(submit(worker, "start", "state"))
        self.assertEqual(state["document"]["family"], "Orbit")
        self.assertFalse(state["canUndo"])
        for i, extra in enumerate([{"expectedRevision": False}, {"prompt": 25},
                                   {"script": "build.py"}, {"id": []}]):
            events = queue.Queue()
            worker.submit(request(str(i), "prompt", prompt="Make it wider") | extra, events.put)
            self.assertEqual(terminal(events)["code"], "INVALID_REQUEST")
        edited = terminal(submit(worker, "edit", "prompt", prompt="Make it wider"))
        self.assertEqual(edited["revision"], 1)
        self.assertTrue(edited["canUndo"])
        self.assertEqual(terminal(submit(worker, "stale", "undo"))["code"], "STALE_REVISION")
        self.assertEqual(terminal(submit(worker, "edit", "undo", 1))["code"], "DUPLICATE_ID")
        undone = terminal(submit(worker, "undo", "undo", 1))
        self.assertTrue(undone["canRedo"])
        self.assertEqual(undone["document"], state["document"])
        self.assertEqual(terminal(submit(worker, "redo", "redo", 2))["document"], edited["document"])

    def test_exports_keep_their_own_reports_and_never_replace_the_preview(self):
        def build(doc, fmt, *, report, glyphs=None):
            if fmt == "vwoff2":
                raise RuntimeError("Incompatible masters")
            report.update(format=fmt, checks=4, warnings=["Layout"] if fmt == "vttf" else [])
            return fmt.encode()

        with patch("typecraft.worker.compile_font", build):
            worker = self.worker(build)
            proof = terminal(submit(worker, "preview", "prompt", prompt="Use rounded"))
            for fmt in ("vttf", "otf", "woff2"):
                exported = terminal(submit(worker, fmt, "export", 1, format=fmt))
                self.assertEqual(exported["revision"], 1)
                self.assertEqual(base64.b64decode(exported["font"]), fmt.encode())
                self.assertEqual(exported["validation"]["format"], fmt)
                self.assertEqual(exported["validation"]["warnings"], ["Layout"] if fmt == "vttf" else [])
            rejected = terminal(submit(worker, "failure", "export", 1, format="vwoff2"))
            self.assertEqual(rejected["code"], "BUILD_FAILED")
            self.assertIn("Incompatible", rejected["message"])
            invalid = terminal(submit(worker, "invalid", "export", 1, format="votf"))
            self.assertEqual(invalid["code"], "INVALID_REQUEST")
            again = terminal(submit(worker, "again", "export", 1))
            for field in ("validation", "format", "font", "revision", "history"):
                self.assertEqual(again[field], proof[field])

    def test_cancellation_fences_late_builds_and_state_stays_responsive(self):
        started, resume = threading.Event(), threading.Event()

        def slow(doc, fmt):
            started.set()
            resume.wait(timeout=3)
            return b"late"

        worker = self.worker(slow)
        self.addCleanup(resume.set)
        first = submit(worker, "old", "prompt", prompt="Make it wider")
        self.assertTrue(started.wait(timeout=2))
        self.assertEqual(first.get(timeout=2)["type"], "progress")
        self.assertEqual(terminal(submit(worker, "read", "state"))["revision"], 0)
        result = terminal(submit(worker, "cancel", "cancel", targetId="old"))
        self.assertEqual(result["type"], "result")
        self.assertEqual(terminal(first)["code"], "CANCELLED")
        second = submit(worker, "new", "prompt", prompt="Use rounded")
        resume.set()
        self.assertEqual(terminal(second)["revision"], 1)
        self.assertEqual(worker.history.current.preset, "rounded")
        self.assertFalse(worker.history.current.design)
        self.assertTrue(first.empty())

    def test_failed_undo_keeps_document_and_cached_proof(self):
        attempts = []

        def once(doc, fmt):
            attempts.append(doc)
            if len(attempts) > 1:
                raise RuntimeError("invalid output")
            return b"proof"

        worker = self.worker(once)
        first = terminal(submit(worker, "create", "prompt", prompt="Use humanist"))
        self.assertEqual(terminal(submit(worker, "undo", "undo", 1))["code"], "BUILD_FAILED")
        export = terminal(submit(worker, "export", "export", 1, format="ttf"))
        self.assertEqual(export["font"], first["font"])
        self.assertEqual(export["revision"], 1)
        self.assertEqual(len(attempts), 2)

    def test_open_validates_before_committing_and_preserves_history(self):
        worker = self.worker()
        prompt = "Create a humanist font called Vega"
        first = terminal(submit(worker, "create", "prompt", prompt=prompt))
        saved = terminal(submit(worker, "save", "save", 1, includeChat=True))["project"]
        reset = terminal(submit(worker, "clear", "reset", 1))
        self.assertEqual(reset["document"]["family"], "Orbit")
        restored = terminal(submit(worker, "prev", "restore", 2, revision=1))
        self.assertEqual(restored["document"], first["document"])
        self.assertEqual(restored["revision"], 3)
        other = self.worker()
        invalid = terminal(submit(other, "broken", "open", project="!!"))
        self.assertEqual(invalid["code"], "INVALID_REQUEST")
        opened = terminal(submit(other, "load", "open", project=saved))
        self.assertEqual(opened["history"][-1], {"revision": 1, "label": prompt})
        self.assertEqual(opened["document"], first["document"])
        self.assertEqual(terminal(submit(other, "undo", "undo", 1))["document"], reset["document"])

        def fail(doc, fmt):
            raise RuntimeError("Cannot build")

        broken = self.worker(fail)
        outcome = terminal(submit(broken, "load", "open", project=saved))
        self.assertEqual(outcome["code"], "BUILD_FAILED")
        self.assertEqual(broken.history.revision, 0)

    def test_newer_prompt_supersedes_inflight_work(self):
        started, resume = threading.Event(), threading.Event()

        def block(doc, fmt):
            started.set()
            resume.wait(timeout=3)
            return doc["family"].encode()

        worker = self.worker(block)
        self.addCleanup(resume.set)
        old = submit(worker, "a", "prompt", prompt="Rename it to Older")
        self.assertTrue(started.wait(timeout=2))
        newer = submit(worker, "b", "prompt", prompt="Rename it to Newer")
        self.assertEqual(terminal(old)["code"], "CANCELLED")
        resume.set()
        final = terminal(newer)
        self.assertEqual(final["revision"], 1)
        self.assertEqual(base64.b64decode(final["font"]), b"Newer")
        self.assertTrue(old.empty())

    def test_stdio_shutdown_and_fresh_restart(self):
        commands = [request("read", "state"), request("stop", "shutdown"), request("extra", "state")]
        data = b'bad json\n' + b''.join(json.dumps(r).encode() + b'\n' for r in commands)
        for _ in range(2):
            proc = subprocess.run([sys.executable, "-m", "typecraft.worker"], input=data,
                                  capture_output=True, check=True, timeout=10)
            error, state, stop = map(json.loads, proc.stdout.splitlines())
            self.assertEqual(error["code"], "INVALID_REQUEST")
            self.assertEqual((state["id"], state["revision"]), ("read", 0))
            self.assertEqual((stop["id"], stop["type"]), ("stop", "result"))

    @unittest.skipUnless(find_spec("pc") and find_spec("fontcel"), "See docs/compiler.md")
    def test_headless_real_build(self):
        from fontTools.ttLib import TTFont

        data = json.dumps(request("make", "prompt", prompt="Create a geometric font called Vega"))
        proc = subprocess.run([sys.executable, "-m", "typecraft.worker"], input=data + "\n",
                              text=True, capture_output=True, check=True, timeout=90)
        events = list(map(json.loads, proc.stdout.splitlines()))
        self.assertEqual(events[0]["type"], "progress")
        output = events[-1]
        self.assertEqual(output["type"], "result", output.get("message"))
        self.assertEqual((output["id"], output["revision"], output["format"]), ("make", 1, "ttf"))
        with TTFont(io.BytesIO(base64.b64decode(output["font"], validate=True))) as font:
            self.assertEqual(font["name"].getDebugName(1), "Vega")
            self.assertIn(ord("R"), font.getBestCmap())
