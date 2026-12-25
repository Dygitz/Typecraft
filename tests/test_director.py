"""Exercise the design director without a live provider or OS keychain."""

import json
import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

from typecraft import provider
from typecraft.director import design_brief, validate_brief

LOCAL = dict(kind="local", model="example", endpoint="http://localhost:11434/v1/chat/completions")
GROQ = dict(kind="cloud", model="openai/gpt-oss-120b",
            endpoint="https://api.groq.com/openai/v1/chat/completions")
BRIEF = {
    "version": 1,
    "concept": "Winter market posters carved into ice.",
    "metrics": {"cap_height": 700, "x_height": 490, "ascender": 750, "descender": -200,
                "stem": 105, "advance": 620, "sidebearing": 50, "slant": -6},
    "strokes": "Flat facets with near-monoline stems.",
    "terminals": "Chisel cuts with a low point at the left.",
    "counters": "Open hexagons with narrow corners.",
    "motifs": ["Tiny triangular chips at outer corners."],
    "constraints": ["Match the angle of the cuts on E and F.", "Repeat the O facets in C and G."],
}


def reply(value=BRIEF, *, raw=None, finish="stop"):
    content = raw if raw is not None else json.dumps(value)
    return 200, json.dumps({"choices": [{"finish_reason": finish, "message": {"content": content}}]}).encode()


class DesignBriefTests(unittest.TestCase):
    def setUp(self):
        self.post = self.enterContext(patch.object(provider, "_post", return_value=reply()))
        self.key = self.enterContext(patch.object(provider, "_key", return_value="test-secret"))
        self.enterContext(patch("typecraft.provider.time.sleep"))

    def test_prompt_is_only_user_data_and_result_round_trips(self):
        prompt = "A winter market in Québec ❄"
        brief = design_brief(prompt, LOCAL)
        self.assertEqual(brief, BRIEF)
        self.assertEqual(validate_brief(json.loads(json.dumps(brief, allow_nan=False))), brief)
        self.key.assert_not_called()
        self.post.assert_called_once()
        _, body, headers = self.post.call_args.args
        payload = json.loads(body)
        self.assertEqual(headers, {"Content-Type": "application/json"})
        self.assertEqual(payload.keys(), {"messages", "model"})
        self.assertEqual(payload["model"], LOCAL["model"])
        system, user = payload["messages"]
        self.assertEqual(system["role"], "system")
        self.assertIn("JSON", system["content"])
        self.assertIn("1000 units per em", system["content"])
        self.assertEqual(user["role"], "user")
        self.assertEqual(json.loads(user["content"]), {"prompt": prompt})

    def test_cloud_json_mode_and_shared_retry_budget(self):
        unsupported = (400, b'{"error":{"param":"response_format","code":"unsupported_parameter"}}')
        self.post.side_effect = [unsupported, reply(BRIEF | {"motifs": []})]
        self.assertEqual(design_brief("No ornaments", GROQ)["motifs"], [])
        self.key.assert_called_once_with(GROQ["endpoint"])
        first, second = self.post.call_args_list
        self.assertEqual(first.args[2]["Authorization"], "Bearer test-secret")
        self.assertNotIn(b"test-secret", first.args[1])
        original = json.loads(first.args[1])
        self.assertEqual(original.pop("response_format"), {"type": "json_object"})
        self.assertEqual(original, json.loads(second.args[1]))
        self.post.side_effect = [unsupported, (503, b"")]
        with self.assertRaisesRegex(provider.ProviderError, "503"):
            design_brief("Hello", GROQ)
        self.assertEqual(self.post.call_count, 4)

    def test_validation_is_offline_and_detaches_mutable_fields(self):
        source = deepcopy(BRIEF)
        brief = validate_brief(source)
        source["metrics"]["stem"] = 20
        source["motifs"].clear()
        source["constraints"].clear()
        self.assertEqual(brief, BRIEF)
        self.post.assert_not_called()
        self.key.assert_not_called()

    def test_no_network_for_invalid_prompt_config_or_cancellation(self):
        for prompt in (None, 1, "", "  ", "a" * 501):
            with self.subTest(prompt=prompt), self.assertRaises(provider.ProviderError):
                design_brief(prompt, GROQ)
        with self.assertRaises(provider.ProviderError):
            design_brief("A", LOCAL | {"endpoint": "http://example.com/chat/completions"})
        with self.assertRaisesRegex(provider.ProviderError, "cancelled"):
            design_brief("A", LOCAL, cancelled=lambda: True)
        self.post.assert_not_called()
        self.key.assert_not_called()

    def test_cancellation_discards_a_reply_and_stops_a_retry(self):
        for response in [reply(), (503, b"")]:
            self.post.return_value = response
            with self.assertRaisesRegex(provider.ProviderError, "cancelled"):
                design_brief("A", LOCAL, cancelled=Mock(side_effect=[False, True]))
        self.assertEqual(self.post.call_count, 2)

    def test_rejects_impossible_metrics_types_and_unknown_fields(self):
        for delta in [
            {"stem": True}, {"slant": 5.0}, {"stem": float("nan")}, {"advance": float("inf")},
            {"cap_height": 751}, {"x_height": 700}, {"descender": 0}, {"ascender": 1050},
            {"advance": 310}, {"sidebearing": -1}, {"baseline": 0}, {"stem": "bold"},
        ]:
            with self.subTest(delta=delta), self.assertRaises(provider.ProviderError):
                validate_brief(BRIEF | {"metrics": BRIEF["metrics"] | delta})
        for delta in [
            {"preset": "rounded"}, {"version": True}, {"version": 2}, {"metrics": {}},
            {"concept": " "}, {"counters": 1}, {"strokes": "x" * 241}, {"terminals": "line\nbreak"},
            {"motifs": ["Ice", " ICE "]}, {"motifs": None}, {"motifs": list("abcde")},
            {"constraints": []}, {"constraints": ["\ud800"]}, {"constraints": [{"op": "set"}]},
        ]:
            with self.subTest(field=list(delta)), self.assertRaises(provider.ProviderError):
                validate_brief(BRIEF | delta)

    def test_invalid_replies_do_not_leak_data_or_trigger_paid_repairs(self):
        for response in [
            (200, b"x" * 65537), reply(raw="sensitive"), reply(finish="length"),
            reply(raw='{"version":1,"version":1}'), reply({"operations": []}),
            reply(BRIEF | {"extra": "sensitive"}), reply({"metrics": []}),
            (400, b'{"error":{"message":"sensitive"}}'),
        ]:
            self.post.reset_mock()
            self.post.return_value = response
            with self.assertRaises(provider.ProviderError) as error:
                design_brief("sensitive", GROQ)
            self.assertNotIn("sensitive", str(error.exception))
            self.assertNotIn("test-secret", str(error.exception))
            self.post.assert_called_once()

    def test_edit_and_brief_schemas_remain_distinct(self):
        with self.assertRaises(provider.ProviderError):
            provider.plan("A", {"family": "Orbit"}, LOCAL)
