"""Exercise the async worker boundary with recorded provider data and real TTFs."""

import base64
import json
import queue
import threading
import unittest
from unittest.mock import patch

from test_proof import BRIEF, CONFIG, GLYPHS, HAS_ENGINE, reply
from test_revise import archive, manifest
from typecraft import expand, project, provider
from typecraft.worker import Worker


@unittest.skipUnless(HAS_ENGINE, "Follow docs/compiler.md for font dependencies")
class StudioTests(unittest.TestCase):
    def setUp(self):
        self.worker = Worker()
        self.addCleanup(self.worker.close)
        self.events = queue.Queue()
        self.post = self.enterContext(patch.object(provider, "_post"))
        self.counter = 0

    def submit(self, method="studio", rev=0, **params):
        self.counter += 1
        key = str(self.counter)
        self.worker.submit(dict(id=key, projectId="test", method=method, expectedRevision=rev,
                                **params), self.events.put)
        return key

    def request(self, action, *, error=None, **params):
        key = self.submit(action=action, **params)
        self.stages = []
        while True:
            event = self.events.get(timeout=15)
            self.assertEqual(event["id"], key)
            if event["type"] != "progress":
                break
            self.stages.append(event["stage"])
        if error:
            self.assertEqual(event["code"], error)
            self.assertNotIn("project", event)
        else:
            self.assertEqual(event["type"], "result", event.get("message"))
            self.assertEqual(event["revision"], 0)
            self.assertTrue(base64.b64decode(event["font"]).startswith(b"\x00\x01\x00\x00"))
        return event

    def create(self):
        self.post.side_effect = [reply(BRIEF), reply({"glyphs": GLYPHS})]
        result = self.request("new", family="Night Candy", sample="O BO", provider=CONFIG, prompt="private concept")
        self.assertEqual(result["studio"]["letters"], "OB")
        self.assertIn("Drawing the sample", self.stages)
        self.post.reset_mock(side_effect=True)
        return result

    def test_proof_edit_decline_reopen_and_offline_export(self):
        first = self.create()
        locked = self.request("lock", project=first["project"], letters="B")
        self.request("edit", project=locked["project"], letters="B", provider=CONFIG,
                     prompt="private edit", error="BUILD_FAILED")
        self.post.assert_not_called()
        widened = GLYPHS["O"] | {"advance": 680}
        self.post.return_value = reply({"glyphs": {"O": widened}})
        draft = self.request("edit", project=locked["project"], letters="O", provider=CONFIG, prompt="private edit")
        context = json.loads(json.loads(self.post.call_args.args[1])["messages"][1]["content"])
        self.assertEqual(context, dict(letters="O", prompt="private edit", current={"O": GLYPHS["O"]}, brief=BRIEF))
        self.assertEqual(draft["studio"]["glyphs"], GLYPHS | {"O": widened})
        self.assertEqual(draft["studio"]["revision"], 2)
        saved = manifest(base64.b64decode(draft["project"]))
        for secret in ("private edit", "private concept", CONFIG["endpoint"], CONFIG["model"]):
            self.assertNotIn(secret, str(saved) + str(draft["studio"]))
        old = self.request("open", project=locked["project"])
        self.assertEqual(old["font"], first["font"])
        self.assertNotEqual(old["font"], draft["font"])
        failed = self.request("export", project=draft["project"], complete=True, error="BUILD_FAILED")
        self.assertIn("missing", failed["message"])
        subset = self.request("export", project=draft["project"], complete=False)
        self.assertEqual(subset["font"], draft["font"])
        unlocked = self.request("unlock", project=subset["project"], letters="B")
        self.assertEqual(unlocked["studio"]["locks"], "")
        self.assertEqual(self.post.call_count, 1)
        self.assertEqual(self.worker.history.revision, 0)

    def test_expansion_uses_disclosed_references_and_replays_as_one_step(self):
        locked = self.request("lock", project=self.create()["project"], letters="B")
        view = locked["studio"]
        self.assertEqual(view["references"], "OB")
        targets = view["missing"][:8]
        self.post.side_effect = [reply({"glyphs": {c: GLYPHS["B"] for c in batch}})
                                 for batch in (targets[:4], targets[4:])]
        expanded = self.request("expand", project=locked["project"], provider=CONFIG, batches=2)
        self.assertIn("6 of 94 characters", self.stages)
        self.assertIn("10 of 94 characters", self.stages)
        for call in self.post.call_args_list:
            context = json.loads(json.loads(call.args[1])["messages"][1]["content"])
            self.assertEqual(context["references"], GLYPHS)
            self.assertEqual(set(context), {"references", "brief", "prompt", "letters"})
        self.assertEqual(expanded["studio"]["letters"], "OB" + targets)
        self.assertEqual(expanded["studio"]["locks"], "B")
        self.assertTrue(any(issue["code"] == "duplicate" and issue["severity"] == "warning"
                            for issue in expanded["studio"]["issues"]))
        self.assertTrue(expanded["studio"]["canUndo"])
        undo = self.request("undo", project=expanded["project"])
        self.assertTrue(undo["studio"]["canRedo"])
        self.assertEqual(undo["font"], locked["font"])
        redo = self.request("redo", project=undo["project"])
        self.assertEqual(redo["font"], expanded["font"])
        self.assertEqual(redo["studio"]["revision"], 4)
        obj = manifest(base64.b64decode(undo["project"]))
        for additions in ({"B": GLYPHS["O"]}, {"A": {}}, {"AB": GLYPHS["B"]}, {}):
            obj["events"][1] = {"add": additions}
            with self.assertRaises(ValueError):
                project.loads(archive(obj), allow_generated=True)

    def test_partial_batch_failure_and_complete_export(self):
        first = self.create()
        self.post.side_effect = [reply({"glyphs": {c: GLYPHS["B"] for c in "ACDE"}}), reply({"glyphs": {}})]
        self.request("expand", project=first["project"], provider=CONFIG, batches=2, error="PROVIDER_FAILED")
        self.assertIn("6 of 94 characters", self.stages)
        self.assertEqual(self.request("open", project=first["project"])["studio"]["letters"], "OB")

        # Begin one character short. The final batch must stop at the end
        # of coverage even if more batches were authorized.
        obj = manifest(base64.b64decode(first["project"]))
        drawing = {"advance": 180, "path": "M40 0 L40 700 L140 700 L140 0 Z"}
        obj["initial"]["glyphs"] = {c: drawing for c in expand.COVERAGE[:-1]}
        almost = base64.b64encode(archive(obj)).decode()
        self.post.reset_mock(side_effect=True)
        self.post.return_value = reply({"glyphs": {"~": drawing}})
        full = self.request("expand", project=almost, provider=CONFIG, batches=24)
        self.assertEqual(full["studio"]["missing"], "")
        self.assertIn("94 of 94 characters", self.stages)
        self.assertEqual(self.request("export", project=full["project"], complete=True)["font"], full["font"])
        self.assertEqual(self.post.call_count, 1)

    def test_wrong_request_stale_and_provider_errors_do_not_publish(self):
        params = dict(family="Night Candy", sample="B", provider=CONFIG, prompt="private")
        self.request("new", **params, rev=1, error="STALE_REVISION")
        self.request("new", **params, secret="secret", error="INVALID_REQUEST")
        self.request("expand", project="", provider=CONFIG, batches=True, error="INVALID_REQUEST")
        self.request("export", project="", complete="no", error="INVALID_REQUEST")
        self.request("open", project="bad!", error="BUILD_FAILED")
        self.post.assert_not_called()
        self.post.return_value = 400, b"private server response"
        failure = self.request("new", **params, error="PROVIDER_FAILED")
        self.assertNotIn("private", str(failure))

    def test_cancel_while_waiting_for_brief_stops_second_request(self):
        entered = threading.Event()
        release = threading.Event()

        def blocked(*args):
            entered.set()
            release.wait(10)
            return reply(BRIEF)

        self.post.side_effect = blocked
        key = self.submit(action="new", family="Night Candy", sample="B", provider=CONFIG, prompt="private")
        self.addCleanup(release.set)
        self.assertTrue(entered.wait(10))
        cancel = self.submit(method="cancel", targetId=key)
        release.set()
        self.worker.close()
        terminal = [event for event in self.events.queue if event["type"] != "progress"]
        self.assertEqual([(e["id"], e["type"]) for e in terminal], [(key, "error"), (cancel, "result")])
        self.assertEqual(terminal[0]["code"], "CANCELLED")
        self.assertEqual(self.post.call_count, 1)
