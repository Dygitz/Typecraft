import base64
import json
import queue
import threading
import unittest
from unittest.mock import patch

from typecraft import project, provider
from typecraft.worker import Worker

CONFIG = dict(kind="local", endpoint="http://127.0.0.1:11434/v1/chat/completions", model="demo")


class WorkerProviderTests(unittest.TestCase):
    def setUp(self):
        self.worker = Worker(compiler=lambda doc, fmt: b"proof")
        self.addCleanup(self.worker.close)
        self.requests = 0

    def send(self, method, revision=0, **params):
        self.requests += 1
        out = queue.Queue()
        self.worker.submit(dict(id=str(self.requests), method=method, projectId="studio",
                                expectedRevision=revision, **params), out.put)
        return out

    @staticmethod
    def result(out):
        while (event := out.get(timeout=5))["type"] == "progress":
            pass
        return event

    def test_model_edit_round_trip_stale_and_undo(self):
        desired = {"operations": [{"op": "set", "key": "stem", "value": 110}]}
        data = {"choices": [{"message": {"content": json.dumps(desired)}}]}
        prompt = "A heavy title for a private report"
        with patch.object(provider, "_post", return_value=(200, json.dumps(data).encode())) as post:
            edited = self.result(self.send("model", prompt=prompt, provider=CONFIG))
            self.assertEqual(edited["document"]["design"]["stem"], 110)
            self.assertEqual(edited["revision"], 1)
            stale = self.result(self.send("model", prompt=prompt, provider=CONFIG))
            self.assertEqual(stale["code"], "STALE_REVISION")
            post.assert_called_once()
        saved = self.result(self.send("save", 1, includeChat=True))
        restored = project.loads(base64.b64decode(saved["project"]))
        self.assertNotIn(prompt, str(restored.snapshot(include_chat=True)))
        self.assertEqual(restored.current.design["stem"], 110)
        self.assertFalse(self.result(self.send("undo", 1))["document"]["design"])

    def test_cancel_during_planning_discards_late_response(self):
        entered, release = threading.Event(), threading.Event()

        def slow(*args, **kwargs):
            entered.set()
            release.wait(4)
            return [{"op": "set", "key": "width", "value": 1.2}]

        with patch.object(provider, "plan", side_effect=slow):
            pending = self.send("model", prompt="Wider", provider=CONFIG)
            self.assertTrue(entered.wait(3))
            self.result(self.send("cancel", targetId="1"))
            self.assertEqual(self.result(pending)["code"], "CANCELLED")
            release.set()
            current = self.result(self.send("prompt", prompt="Use rounded"))
            self.assertEqual(current["revision"], 1)
            self.assertFalse(current["document"]["design"])

    def test_worker_never_echoes_keychain_errors(self):
        with patch.object(provider, "credential", side_effect=RuntimeError("fake-secret")):
            reply = self.result(self.send("credential", provider=CONFIG, secret="fake-secret"))
        self.assertEqual(reply["code"], "KEYCHAIN_FAILED")
        self.assertNotIn("fake-secret", str(reply))
