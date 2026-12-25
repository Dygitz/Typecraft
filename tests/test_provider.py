"""All connections and credential stores are fakes, including on developer machines."""

import json
import ssl
import sys
import unittest
from unittest.mock import Mock, patch

from typecraft import provider
from typecraft.document import Document

LOCAL = {"kind": "local", "model": "tiny:1", "endpoint": "http://localhost:11434/v1/chat/completions"}
CLOUD = {"kind": "cloud", "model": "demo/test", "endpoint": "https://service.example/v1/chat/completions"}
GROQ = dict(kind="cloud", model="openai/gpt-oss-120b",
            endpoint="https://api.groq.com/openai/v1/chat/completions")
WIDER = {"op": "set", "key": "width", "value": 1.1}
TILT = {"op": "glyph", "glyph": "R", "action": "slant", "value": 12}
FAKE = "fake-for-tests-only"


def response(operations=None, *, raw=None):
    content = raw if raw is not None else json.dumps({"operations": operations})
    return json.dumps({"choices": [{"message": {"content": content}}]}).encode()


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = Document("Private Font", "slab", {"stem": 81},
                                 ({"glyph": "X", "op": "advance", "value": 15},)).to_dict()
        self.http = self.enterContext(patch("typecraft.provider.http.client.HTTPConnection"))
        self.https = self.enterContext(patch("typecraft.provider.http.client.HTTPSConnection"))
        self.keychain = self.enterContext(patch("typecraft.provider._keychain"))
        self.sleep = self.enterContext(patch("typecraft.provider.time.sleep"))
        self.secrets = {}
        vault = self.keychain.return_value
        vault.set_password.side_effect = lambda s, u, p: self.secrets.update({(s, u): p})
        vault.get_password.side_effect = lambda s, u: self.secrets.get((s, u))
        vault.delete_password.side_effect = lambda s, u: self.secrets.pop((s, u))
        for connection in (self.http, self.https):
            reply = connection.return_value.getresponse.return_value
            reply.status = 200
            reply.read.return_value = response([WIDER, TILT])

    def test_local_payload_contains_only_approved_context(self):
        ops = provider.plan("Wider, then lean R", self.snapshot, LOCAL)
        self.assertEqual(ops, [WIDER, TILT])
        self.keychain.assert_not_called()
        self.https.assert_not_called()
        self.http.assert_called_once_with("127.0.0.1", 11434, timeout=30)
        method, path, body, headers = self.http.return_value.request.call_args.args
        self.assertEqual((method, path), ("POST", "/v1/chat/completions"))
        self.assertEqual(headers, {"Content-Type": "application/json"})
        payload = json.loads(body)
        self.assertEqual(payload.keys(), {"model", "messages"})
        self.assertEqual(payload["model"], "tiny:1")
        system, user = payload["messages"]
        self.assertEqual(system["role"], "system")
        self.assertEqual(json.loads(user["content"]), {
            "prompt": "Wider, then lean R", "preset": "slab", "design": {"stem": 81}})
        self.assertNotIn(b"Private Font", body)
        self.assertNotIn("overrides", json.loads(user["content"]))
        self.http.return_value.close.assert_called_once()

    def test_cloud_key_is_bound_to_exact_url_and_not_message_content(self):
        provider.credential(CLOUD, FAKE)
        for url in ("https://other.example/v1/chat/completions",
                    "https://service.example/V1/chat/completions"):
            with self.assertRaises(provider.ProviderError):
                provider.plan("Hi", self.snapshot, CLOUD | {"endpoint": url})
        self.https.assert_not_called()
        provider.plan("Hi", self.snapshot, CLOUD)
        self.https.assert_called_once_with("service.example", None, timeout=30, context=None)
        _, _, body, headers = self.https.return_value.request.call_args.args
        self.assertEqual(headers["Authorization"], "Bearer " + FAKE)
        self.assertNotIn(FAKE.encode(), body)
        provider.credential(CLOUD, "")
        self.assertEqual(self.secrets, {})
        with self.assertRaises(provider.ProviderError):
            provider.plan("Hi", self.snapshot, CLOUD)
        self.assertEqual(self.https.call_count, 1)

    def test_packaged_mac_uses_bundled_roots_for_groq(self):
        provider.credential(GROQ, FAKE)
        bundle = Mock()
        bundle.where.return_value = "/bundle/cacert.pem"
        with patch.object(sys, "platform", "darwin"), patch.object(sys, "frozen", True, create=True), \
                patch.dict(sys.modules, {"certifi": bundle}), patch.object(ssl, "create_default_context") as make:
            provider.plan("Make it wide", self.snapshot, GROQ)
        make.assert_called_once_with(cafile="/bundle/cacert.pem")
        self.https.assert_called_once_with("api.groq.com", None, timeout=30, context=make.return_value)
        self.assertEqual(self.https.return_value.request.call_args.args[1], "/openai/v1/chat/completions")

    def test_groq_json_mode_is_scoped_to_official_endpoint_and_models(self):
        for config, enabled in [
            (GROQ, True), (GROQ | {"model": "openai/gpt-oss-20b"}, True),
            (GROQ | {"model": "another-model"}, False),
            (CLOUD | {"model": GROQ["model"]}, False),
        ]:
            with self.subTest(config=config):
                provider.credential(config, FAKE)
                provider.plan("dripping capitals", self.snapshot, config)
                payload = json.loads(self.https.return_value.request.call_args.args[2])
                self.assertEqual(payload.get("response_format"), {"type": "json_object"} if enabled else None)
                self.assertIn("JSON", payload["messages"][0]["content"])
                self.assertNotIn(FAKE, str(payload))

    def test_groq_unsupported_format_retries_once_with_identical_messages(self):
        provider.credential(GROQ, FAKE)
        client = self.https.return_value
        rejection = json.dumps({"error": {"message": "response_format is not supported"}}).encode()
        edit = dict(op="decorate", target="uppercase", effect="drips", size=125)
        client.getresponse.side_effect = [Mock(status=400, read=lambda _: rejection),
                                          Mock(status=200, read=lambda _: response([edit]))]
        self.assertEqual(provider.plan("dripping capitals", self.snapshot, GROQ), [edit])
        first, retry = client.request.call_args_list
        original = json.loads(first.args[2])
        self.assertEqual(original.pop("response_format"), {"type": "json_object"})
        self.assertEqual(original, json.loads(retry.args[2]))
        self.assertEqual(first.args[3], retry.args[3])
        self.assertEqual(json.loads(original["messages"][1]["content"])["prompt"], "dripping capitals")

    def test_400_errors_are_bounded_redacted_and_do_not_trigger_blind_retries(self):
        provider.credential(GROQ, FAKE)
        client = self.https.return_value
        reply = client.getresponse.return_value
        reply.status = 400
        for error, reason in [
            ({"code": "json_validate_failed", "failed_generation": FAKE}, "valid JSON"),
            ({"code": "context_length_exceeded"}, "too long"),
            ({"code": "model_decommissioned"}, "model"),
            ({"message": "response_format is required"}, "format"),
            ({"message": FAKE}, "HTTP 400"),
            ({"message": [FAKE], "code": {}}, "HTTP 400"),
            (None, "HTTP 400"),
        ]:
            client.reset_mock()
            reply.read.return_value = json.dumps({"error": error}).encode()
            with self.subTest(error=error), self.assertRaisesRegex(provider.ProviderError, reason) as caught:
                provider.plan(FAKE, self.snapshot, GROQ)
            reply.read.assert_called_once_with(8193)
            self.assertEqual(client.request.call_count, 1)
            self.assertNotIn(FAKE, str(caught.exception))
        for data in [b"not JSON", b"[]", b"x" * 8193]:
            reply.read.return_value = data
            with self.assertRaisesRegex(provider.ProviderError, "HTTP 400"):
                provider.plan("test", self.snapshot, GROQ)
        self.sleep.assert_not_called()

    def test_format_fallback_shares_retry_budget_and_still_validates(self):
        provider.credential(GROQ, FAKE)
        rejected = (400, b'{"error":{"param":"response_format","code":"unsupported_parameter"}}')
        for outcomes in [[rejected, (503, b"")], [(503, b""), rejected],
                         [rejected, (200, response([WIDER | {"value": 4}]))]]:
            with patch.object(provider, "_post", side_effect=outcomes) as post:
                with self.assertRaises(provider.ProviderError):
                    provider.plan("test", self.snapshot, GROQ)
                self.assertEqual(post.call_count, 2)
        with patch.object(provider, "_post", return_value=rejected) as post:
            with self.assertRaisesRegex(provider.ProviderError, "cancelled"):
                provider.plan("test", self.snapshot, GROQ, cancelled=Mock(side_effect=[False, True]))
            post.assert_called_once()
        with patch.object(provider, "_post", return_value=rejected) as post:
            with self.assertRaisesRegex(provider.ProviderError, "400"):
                provider.plan("test", self.snapshot, LOCAL)
            post.assert_called_once()

    def test_model_errors_distinguish_empty_invalid_and_truncated_without_leaks(self):
        truncated = {"choices": [{"finish_reason": "length", "message": {"content": FAKE}}]}
        for data, reason in [
            (response([]), "no changes"), (response(raw=FAKE), "JSON"),
            (response([WIDER, WIDER]), "more than once"),
            (response([WIDER, TILT | {"value": 99}]), "limits"),
            (response([{"op": FAKE}]), "unsupported"),
            (json.dumps(truncated).encode(), "cut short"),
        ]:
            self.http.return_value.getresponse.return_value.read.return_value = data
            with self.subTest(reason=reason), self.assertRaisesRegex(provider.ProviderError, reason) as error:
                provider.plan("Hi", self.snapshot, LOCAL)
            self.assertNotIn(FAKE, str(error.exception))
        self.sleep.assert_not_called()

    def test_unreadable_bundle_fails_before_network_without_retry(self):
        provider.credential(CLOUD, FAKE)
        with patch.object(sys, "platform", "darwin"), patch.object(sys, "frozen", True, create=True), \
                patch.dict(sys.modules, {"certifi": Mock()}), \
                patch.object(ssl, "create_default_context", side_effect=FileNotFoundError(FAKE)):
            with self.assertRaisesRegex(provider.ProviderError, "certificates") as error:
                provider.plan("Make it wide", self.snapshot, CLOUD)
        self.assertNotIn(FAKE, str(error.exception))
        self.https.assert_not_called()
        self.sleep.assert_not_called()

    def test_invalid_configuration_fails_before_keychain_or_network(self):
        for config in [
            None, {}, LOCAL | {"secret": FAKE}, LOCAL | {"model": "two\nlines"},
            CLOUD | {"endpoint": "http://service.example/chat/completions"},
            CLOUD | {"endpoint": "https://user:pass@service.example/chat/completions"},
            CLOUD | {"endpoint": "https://service.example/chat/completions?api_key=fake"},
            LOCAL | {"endpoint": "http://localhost.example/chat/completions"},
            LOCAL | {"endpoint": "http://127.0.0.1:65536/chat/completions"},
            LOCAL | {"endpoint": "http://localhost@remote.example/chat/completions"},
            LOCAL | {"endpoint": "http://[::2]/chat/completions"},
        ]:
            with self.subTest(config=config), self.assertRaises(provider.ProviderError):
                provider.plan("Hi", self.snapshot, config)
        for text in ["", "a" * 501, None]:
            with self.assertRaises(provider.ProviderError):
                provider.plan(text, self.snapshot, CLOUD)
        for config, secret in [(LOCAL, FAKE), (CLOUD, "bad\r\nkey"), (CLOUD, None)]:
            with self.assertRaises(provider.ProviderError):
                provider.credential(config, secret)
        self.keychain.assert_not_called()
        self.http.assert_not_called()
        self.https.assert_not_called()

    def test_keychain_errors_are_redacted_and_never_fall_back(self):
        self.keychain.side_effect = RuntimeError(FAKE)
        with self.assertRaises(provider.ProviderError) as error:
            provider.credential(CLOUD, FAKE)
        self.assertNotIn(FAKE, str(error.exception))
        with self.assertRaises(provider.ProviderError):
            provider.plan("Hi", self.snapshot, CLOUD)
        self.https.assert_not_called()

    def test_bad_output_rejects_entire_batch_without_retry(self):
        reply = self.http.return_value.getresponse.return_value
        for data in [
            response([]), response([WIDER, WIDER]), response([TILT] * 17),
            response([WIDER, TILT | {"value": 99}]), response([WIDER | {"value": True}]),
            response([WIDER | {"key": "drawing"}]), response([{"op": "drawing"}]),
            response([TILT | {"path": "/tmp/file"}]), response([None]), response([[1]]),
            response(raw='{"operations":[],"operations":[{"op":"set","key":"width","value":1}]}'),
            response(raw=FAKE), FAKE.encode(), b"x" * 65537,
        ]:
            reply.read.return_value = data
            with self.subTest(data=data[:50]), self.assertRaises(provider.ProviderError) as error:
                provider.plan("Hi", self.snapshot, LOCAL)
            self.assertNotIn(FAKE, str(error.exception))
        reply.read.assert_called_with(65537)
        self.sleep.assert_not_called()
        self.assertEqual(self.snapshot["design"], {"stem": 81})

    def test_retries_once_with_same_payload_then_stops(self):
        client = self.http.return_value
        client.getresponse.side_effect = [TimeoutError(FAKE), Mock(status=200, read=lambda _: response([WIDER]))]
        self.assertEqual(provider.plan("Hi", self.snapshot, LOCAL), [WIDER])
        self.assertEqual(client.request.call_args_list[0], client.request.call_args_list[1])
        self.assertEqual(client.request.call_count, 2)
        client.reset_mock()
        client.getresponse.side_effect = None
        client.getresponse.return_value.status = 429
        with self.assertRaisesRegex(provider.ProviderError, "429"):
            provider.plan("Hi", self.snapshot, LOCAL)
        self.assertEqual(client.request.call_count, 2)
        client.getresponse.return_value.read.assert_not_called()

    def test_no_redirects_or_retries_for_auth_and_tls_errors(self):
        provider.credential(CLOUD, FAKE)
        client = self.https.return_value
        for status in [301, 307, 401, 403]:
            client.getresponse.return_value.status = status
            with self.assertRaisesRegex(provider.ProviderError, str(status)):
                provider.plan("Hi", self.snapshot, CLOUD)
        client.getresponse.side_effect = ssl.SSLError(FAKE)
        with self.assertRaises(provider.ProviderError) as error:
            provider.plan("Hi", self.snapshot, CLOUD)
        self.assertNotIn(FAKE, str(error.exception))
        self.assertEqual(client.request.call_count, 5)
        self.sleep.assert_not_called()

    def test_cancel_before_retry_prevents_second_send(self):
        self.http.return_value.getresponse.return_value.status = 503
        with self.assertRaisesRegex(provider.ProviderError, "cancelled"):
            provider.plan("Hi", self.snapshot, LOCAL, cancelled=Mock(side_effect=[False, True]))
        self.assertEqual(self.http.return_value.request.call_count, 1)
