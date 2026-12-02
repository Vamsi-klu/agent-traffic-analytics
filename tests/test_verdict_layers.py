"""What a verdict's layers say agrees with what decided it (agentcake/detect/verdict.py _layers and confidence.py).

    python3 -I -m unittest discover -s tests -p test_verdict_layers.py -v      (from the AgentCake folder)

A soft trace counts only with company (verdict_soft.py: another trace, or agent behaviour); a name does not back it.
When a name alone makes the session an agent's, a lone soft trace beside it stays a soft trace alone: the environment
layer leans to an agent at the calibration's env_soft_alone, not as a counted trace (env_counted).
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from verdict_cases import AGENT_RUN, ANTIGRAVITY, MANUS, behavior, evidence, hit  # noqa: E402
from agentcake.detect import env_signals, keydirectory, markers, touch_device, verdict, webbotauth  # noqa: E402

LEAK = "env.auto.cdp-runtime-leak"  # soft: a person with DevTools open has it too


class SoftTraceBesideAName(unittest.TestCase):
    def test_a_name_does_not_make_a_lone_soft_trace_counted(self):
        alone = verdict.decide(evidence(mode="local", uas=MANUS, hits=[hit(LEAK)]))
        self.assertEqual((alone["class"], alone["name"]), ("agent", "manus"))
        self.assertEqual(alone["layers"]["environment"]["state"], "unsure")

    def test_with_agent_behaviour_it_counts(self):
        backed = verdict.decide(evidence(mode="local", uas=MANUS, hits=[hit(LEAK)],
                                         behavior_result=behavior("agent", AGENT_RUN)))
        self.assertEqual(backed["layers"]["environment"]["state"], "agent")


class SecondRound(unittest.TestCase):
    """Values of another shape and a neutral name, from the review's second round."""

    def test_a_signer_url_whose_port_is_no_port_names_no_signer(self):
        settings = webbotauth.load_settings()
        self.assertIsNone(keydirectory.signer_identifier("https://muse.ai:" + "9" * 5000, settings))
        self.assertIsNone(keydirectory.signer_identifier("https://muse.ai:65536", settings))
        self.assertEqual(keydirectory.signer_identifier("https://muse.ai:443", settings), "muse.ai")

    def test_a_global_scan_finds_names_only(self):
        auto = {"t": 1, "ty": "auto", "globalsAtLoad": {"exposed_installed": [None, 7], "playwright_globals": ["__pw"]}}
        signals = env_signals.from_cake([{"v": 1, "s": "s", "pv": "p", "seq": 0, "t": 1, "x": [auto]}])
        found = signals["pages"][0]["auto"]["globals"]
        self.assertEqual((found["exposed_installed"], found["playwright_globals"]), ([], ["__pw"]))

    def test_a_marks_state_of_true_is_no_one(self):
        """The format's marks say 1 or 0 (Python takes JSON's true for 1): true lights no indicator."""
        records = [{"t": 10, "ty": "markers", "why": "start", "list": "1", "every_ms": 250},
                   {"t": 20, "ty": "marker", "m": "claude-chrome.working", "on": True}]
        self.assertEqual(markers.page_marks(records, until=100)["spans"], [])
        self.assertEqual(len(markers.page_marks([records[0], dict(records[1], on=1)], until=100)["spans"]), 1)

    def test_a_key_of_a_type_that_is_no_text_leaves_the_others_in_the_directory(self):
        good = {"kty": "OKP", "crv": "Ed25519", "x": "11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo"}
        directory = keydirectory.KeyDirectory({"a.example": [{"kty": []}, good]}, webbotauth.load_settings())
        self.assertIsNotNone(directory)

    def test_a_request_target_no_url_reader_can_read_is_unrebuildable(self):
        from agentcake.detect import httpsig
        with self.assertRaises(httpsig.ComponentError):
            httpsig._split_target("https://[::1/path")

    def test_the_uploads_are_compared_with_the_pages_rule_0_keeps(self):
        env = {"t": 2, "ty": "env", "env": {"userAgent": "UA-1"}}
        batches = [{"v": 1, "s": "s", "pv": "a", "seq": 0, "t": 1, "x": [{"t": 1, "ty": "page", "n": 1}]},
                   {"v": 1, "s": "s", "pv": "b", "seq": 0, "t": 2, "x": [{"t": 2, "ty": "page", "n": 2}, env]}]
        uploads = [{"headers": {"user-agent": ["UA-1"], "sec-fetch-mode": ["cors"]}}]
        signals = env_signals.from_cake(batches, uploads, left_out={"b"})
        self.assertIsNone((signals.get("collect") or {}).get("ua_as_page"))

    def test_a_mobile_hint_that_is_not_true_is_no_phone(self):
        page = {"env": {"uaData": {"mobile": "false"}, "anyPointer": ["fine"]}}
        self.assertFalse(touch_device.claimed([page]))
        self.assertTrue(touch_device.claimed([{"env": {"uaData": {"mobile": True}, "anyPointer": ["fine"]}}]))

    def test_a_browsers_own_name_beside_a_tool_takes_no_confidence_from_the_tool(self):
        # one of the uploads came with the page's own User-Agent: the uploads' claims count (the owner's O15 (b))
        uas = {"page": [ANTIGRAVITY], "collector": [ANTIGRAVITY, "curl/8.0"], "server": []}
        found = verdict.decide(evidence(mode="local", uas=uas))
        self.assertEqual(found["class"], "agent")
        self.assertNotEqual(found["confidence"], "unsure")



class SixthRound(unittest.TestCase):
    """From the review's sixth round."""

    def test_the_evaluation_reads_no_name_from_a_server_half_rule_0_does_not_use(self):
        """A page request a browser made to prefetch says nothing of the visitor: the server leaves its User-Agent
        out (rule 0), and the evaluation now does too."""
        from agentcake.evaluation import evidence as evaluation_evidence
        page = {"env": {"userAgent": "Mozilla/5.0 Chrome/157.0.0.0"},
                "nav": {"headers": {"sec-purpose": "prefetch", "user-agent": "Manus-User/1.0"}}}
        built = evaluation_evidence.from_signals({"pages": [page]})
        self.assertNotIn("Manus-User/1.0", built["user_agents"].get("server") or [])

if __name__ == "__main__":
    unittest.main()
