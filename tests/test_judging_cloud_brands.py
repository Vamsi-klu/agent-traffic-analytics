"""Grok Bot's cloud computer and Muse's cloud browser, told apart by the brand list (agentcake/data/env_rules.json).

    python3 -I -m unittest discover -s tests -p test_judging_cloud_brands.py -v      (from the repository root)

Both run 1Password, so botscent's Muse reason (1Password's credential accessors, Linux x86_64, Chrome 139+,
SwiftShader) holds on both: in recordings on a test shop (2026-11-26 and 27), on every page of Grok Bot's 26 runs
and of Muse's 20. The brand list tells them apart there: Grok Bot's browser reports Google Chrome (as botscent's own
Grok Bot signs say), Muse's only Chromium. So a page with the reason names Grok Bot with the Google Chrome brand and
Muse with a brand list without it; a page without a brand list (cake.js records none where the browser offers no
userAgentData) still says an agent is here, but names neither. Pages that disagree name nobody. Each page counts as
before: one prerendered and never shown says nothing. The records below have the recordings' shape and values (a
browser's, no visitor's data). Through collect and judging, as a site's uploads are judged.
"""
import json, os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from test_judging import SID, T0, JudgingCase, clicks, visit_batch  # noqa: E402
from verdict_cases import AGENT_RUN, behavior, evidence, hit, run  # noqa: E402
from agentcake import judging  # noqa: E402
from agentcake.detect import verdict  # noqa: E402

GROK_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156.0.0.0 Safari/537.36"
MUSE_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36"
GROK_BRANDS = (("Not:A-Brand", "8"), ("Chromium", "156"), ("Google Chrome", "156"))
MUSE_BRANDS = (("Chromium", "157"), ("Not-A.Brand", "99"))
GROK_GPU = "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)"
MUSE_GPU = "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (LLVM 10.0.0) (0x0000C0DE)), SwiftShader driver)"
PASSWORD_MANAGER = "muse.cloud-browser.password-manager"  # botscent's reason on both machines
GROK_RULE, MUSE_RULE, UNNAMED_RULE = ("env.product.grok-bot-password-manager", "env.product.muse",
                                      "env.cloud.password-manager")
HUMANLIKE = "behavior.humanlike-cloud-agent"
OTHER_PV = "e4c0a1b2c3d4e5f60718293a4b5c6d7e"


def cloud_page(ua, brands, gpu, n_clicks=1, reason=True, screen=(1920, 1080), machine=None):
    """One page view of a cloud browser with 1Password: its env record (brands None: the browser offers no
    userAgentData, which cake.js records as null; machine: its processor cores and memory in GB, none recorded by
    default) and botscent's record (reason False: botscent found nothing)."""
    env = {"userAgent": ua, "platform": "Linux x86_64", "vendor": "Google Inc.", "languages": ["en-US", "en"],
           "screen": {"w": screen[0], "h": screen[1]}, "webgl": {"vendor": "Google Inc. (Google)", "renderer": gpu},
           "hasFocus": True, "visibilityState": "visible",
           "uaData": None if brands is None else {"brands": [{"brand": b, "version": v} for b, v in brands],
                                                   "platform": "Linux", "mobile": False}}
    if machine:
        env["hardwareConcurrency"], env["deviceMemory"] = machine
    body = visit_batch(0, T0, clicks(n_clicks, T0), ua=ua)
    body["x"] += [{"t": T0 + 3, "ty": "env", "env": env},
                  {"t": T0 + 5, "ty": "botscent", "why": "start", "type": "agent" if reason else "human",
                   "agent": "muse" if reason else None, "reasons": [PASSWORD_MANAGER] if reason else [], "ver": "1.2.0"}]
    return body


class TwoCloudBrowsersWithOnePasswordManager(JudgingCase):
    def judged(self, *bodies):
        """Upload the page views in order and judge the session (opening it judges what the interval held back)."""
        for index, body in enumerate(bodies):
            self.post(body, T0 + index * 1000)
        judging.on_open(SID, T0 + len(bodies) * 1000)
        verdict_class, name, reasons, detail = self.row("verdict_class", "agent_name", "reasons", "verdict_detail")
        candidates = set(self.con.execute("SELECT name, method FROM labels WHERE session_id=?", (SID,)))
        return verdict_class, name, {reason["id"] for reason in json.loads(reasons)}, candidates, json.loads(detail)

    def test_grok_bots_cloud_computer_is_named_grok_bot_not_muse(self):
        verdict_class, name, ids, candidates, _ = self.judged(cloud_page(GROK_UA, GROK_BRANDS, GROK_GPU))
        self.assertEqual((verdict_class, name), ("agent", "grok-bot"))
        self.assertIn(GROK_RULE, ids)
        self.assertFalse({MUSE_RULE, UNNAMED_RULE, "name.disagree", "name.outranked"} & ids)
        self.assertEqual(candidates, {("grok-bot", "product-rule")})

    def test_muses_cloud_browser_stays_muse(self):
        verdict_class, name, ids, candidates, _ = self.judged(cloud_page(MUSE_UA, MUSE_BRANDS, MUSE_GPU))
        self.assertEqual((verdict_class, name), ("agent", "muse"))
        self.assertIn(MUSE_RULE, ids)
        self.assertFalse({GROK_RULE, UNNAMED_RULE} & ids)
        self.assertEqual(candidates, {("muse", "product-rule")})

    def test_a_page_with_no_brand_list_says_an_agent_is_here_and_names_nobody(self):
        verdict_class, name, ids, candidates, detail = self.judged(cloud_page(MUSE_UA, None, MUSE_GPU))
        self.assertEqual((verdict_class, name, detail["category"]), ("agent", None, "cloud_browser"))
        self.assertIn(UNNAMED_RULE, ids)
        self.assertFalse({MUSE_RULE, GROK_RULE} & ids)
        self.assertEqual(candidates, set())

    def test_an_empty_brand_list_names_nobody_either(self):
        """An empty brand list says no more than none: the page still says an agent is here, and names neither (an
        empty brand list is an automation trace of its own, so the session is in the Automated browser row)."""
        verdict_class, name, ids, candidates, _ = self.judged(cloud_page(MUSE_UA, (), MUSE_GPU))
        self.assertEqual((verdict_class, name), ("agent", None))
        self.assertIn(UNNAMED_RULE, ids)
        self.assertFalse({MUSE_RULE, GROK_RULE} & ids)
        self.assertEqual(candidates, set())

    def test_a_page_with_no_brand_list_leaves_the_name_to_the_page_that_has_one(self):
        verdict_class, name, ids, _, _ = self.judged(cloud_page(GROK_UA, None, GROK_GPU),
                                                     dict(cloud_page(GROK_UA, GROK_BRANDS, GROK_GPU), pv=OTHER_PV))
        self.assertEqual((verdict_class, name), ("agent", "grok-bot"))
        self.assertTrue({GROK_RULE, UNNAMED_RULE} <= ids)
        self.assertNotIn("name.disagree", ids)

    def test_pages_whose_brand_lists_disagree_name_nobody(self):
        verdict_class, name, ids, _, _ = self.judged(cloud_page(MUSE_UA, MUSE_BRANDS, MUSE_GPU),
                                                     dict(cloud_page(GROK_UA, GROK_BRANDS, GROK_GPU), pv=OTHER_PV))
        self.assertEqual((verdict_class, name), ("agent", None))
        self.assertIn("name.disagree", ids)

    def test_a_prerendered_page_never_shown_says_nothing(self):
        """A person's visible page beside a prerendered page with the reason, never shown: it stays the person's. The
        prerender's records say hidden, as a prerender's do (one that saw the page visible proves it was shown)."""
        person = cloud_page(GROK_UA, GROK_BRANDS, GROK_GPU, n_clicks=8, reason=False)
        hidden = dict(cloud_page(GROK_UA, GROK_BRANDS, GROK_GPU, n_clicks=0), pv=OTHER_PV)
        hidden["x"][0] = dict(hidden["x"][0], prerendering=True, nav="prerender", vis="hidden")
        next(record for record in hidden["x"] if record["ty"] == "env")["env"].update(visibilityState="hidden",
                                                                                      hasFocus=False)
        verdict_class, name, ids, _, _ = self.judged(person, hidden)
        self.assertEqual((verdict_class, name), ("human", None))
        self.assertFalse({MUSE_RULE, GROK_RULE, UNNAMED_RULE} & ids)

    def test_with_no_brand_list_human_looking_actions_make_human_and_agent(self):
        """The cost of naming nobody: verdict.json "mixed" "handoff_only" goes by name, so without one the human-looking
        actions in such a browser count as a person's, as they did for Muse before 0.6.3."""
        verdict_class, name, ids, _, _ = self.judged(cloud_page(MUSE_UA, None, MUSE_GPU, n_clicks=8))
        self.assertEqual((verdict_class, name), ("mixed", None))
        self.assertIn(UNNAMED_RULE, ids)
        self.assertNotIn(HUMANLIKE, ids)

    def test_both_botscent_reasons_on_a_google_chrome_page_name_grok_bot(self):
        """botscent's own Grok Bot reason and the password manager's, with the Google Chrome brand: both rules name
        Grok Bot (they used to disagree with the Muse rule), so its human-looking actions are its own."""
        page = cloud_page(GROK_UA, GROK_BRANDS, GROK_GPU, n_clicks=8)
        page["x"][-1]["reasons"].append("grok.cloud-computer.environment")
        verdict_class, name, ids, _, _ = self.judged(page)
        self.assertEqual((verdict_class, name), ("agent", "grok-bot"))
        self.assertTrue({GROK_RULE, "env.product.grok-bot", HUMANLIKE} <= ids)
        self.assertNotIn("name.disagree", ids)

    def test_human_looking_actions_in_grok_bots_computer_are_grok_bots_own(self):
        """verdict.json "mixed" "handoff_only" lists grok-bot, so Grok Bot's human-looking actions stay its own."""
        verdict_class, name, ids, _, _ = self.judged(cloud_page(GROK_UA, GROK_BRANDS, GROK_GPU, n_clicks=8))
        self.assertEqual((verdict_class, name), ("agent", "grok-bot"))
        self.assertIn(HUMANLIKE, ids)


GROK_SCREEN = (1920, 1200)  # Grok Bot's cloud computer in the recordings of 2026-11-26 and 27
GROK_MACHINE = (6, 16)  # its processor cores and memory in GB: common values, which only narrow the match
GROK_COMPUTER = "env.product.grok-bot-computer"


class GrokBotsComputerWithout1Password(JudgingCase):
    """Grok Bot's cloud computer as recorded in November 2026 (Linux, Google Chrome 139+, SwiftShader Subzero, a
    1920x1200 screen, 6 cores and 16 GB) names Grok Bot without botscent's reason, should it drop 1Password."""

    def judged(self, body):
        self.post(body, T0)
        judging.on_open(SID, T0 + 1000)
        verdict_class, name, reasons = self.row("verdict_class", "agent_name", "reasons")
        return verdict_class, name, {reason["id"] for reason in json.loads(reasons)}

    def test_the_computer_alone_names_grok_bot(self):
        page = cloud_page(GROK_UA, GROK_BRANDS, GROK_GPU, reason=False, screen=GROK_SCREEN, machine=GROK_MACHINE)
        verdict_class, name, ids = self.judged(page)
        self.assertEqual((verdict_class, name), ("agent", "grok-bot"))
        self.assertIn(GROK_COMPUTER, ids)
        self.assertFalse({GROK_RULE, MUSE_RULE, UNNAMED_RULE} & ids)

    def test_its_human_looking_actions_are_grok_bots_own(self):
        page = cloud_page(GROK_UA, GROK_BRANDS, GROK_GPU, n_clicks=8, reason=False, screen=GROK_SCREEN,
                          machine=GROK_MACHINE)
        verdict_class, name, ids = self.judged(page)
        self.assertEqual((verdict_class, name), ("agent", "grok-bot"))
        self.assertIn(HUMANLIKE, ids)

    def test_with_1password_too_both_rules_name_grok_bot(self):
        page = cloud_page(GROK_UA, GROK_BRANDS, GROK_GPU, screen=GROK_SCREEN, machine=GROK_MACHINE)
        verdict_class, name, ids = self.judged(page)
        self.assertEqual((verdict_class, name), ("agent", "grok-bot"))
        self.assertTrue({GROK_COMPUTER, GROK_RULE} <= ids)
        self.assertNotIn("name.disagree", ids)

    def test_a_person_taking_over_keeps_their_stretch(self):
        """A hand-off on the timeline: Mixed, the person's stretch theirs (handoff_only applies without one only)."""
        takeover = behavior("agent", AGENT_RUN, run("human", 61, 120, 15, 0.08))
        result = verdict.decide(evidence(hits=[hit(GROK_COMPUTER)], behavior_result=takeover))
        self.assertEqual((result["class"], result["name"]), ("mixed", "grok-bot"))
        self.assertEqual([(h["from"], h["to"]) for h in result["handoffs"]], [("agent", "human")])
        self.assertEqual([segment["who"] for segment in result["segments"]], ["agent", "human"])

    def test_another_screen_brand_or_size_is_not_grok_bots_computer(self):
        for brands, screen, machine in ((GROK_BRANDS, (1920, 1080), GROK_MACHINE),
                                        (MUSE_BRANDS, GROK_SCREEN, GROK_MACHINE), (GROK_BRANDS, GROK_SCREEN, (8, 16)),
                                        (GROK_BRANDS, GROK_SCREEN, (6, 8)), (GROK_BRANDS, GROK_SCREEN, None)):
            with self.subTest(brands=brands, screen=screen, machine=machine):
                self.setUp()
                page = cloud_page(GROK_UA, brands, GROK_GPU, reason=False, screen=screen, machine=machine)
                _, _, ids = self.judged(page)
                self.assertNotIn(GROK_COMPUTER, ids)


class AChromiumOnALinuxMachineWithoutAGPU(JudgingCase):
    """Linux, Chrome 139+, SwiftShader's LLVM renderer, only the Chromium brand, 1920 x 1080, no 1Password: Muse's cloud
    browser, but also a person's virtual machine without a GPU and many Chromium cloud agents. The two soft rules that
    hold there (Linux SwiftShader, a Chromium-only brand list) are one kind of evidence (the software_or_chromium
    family) and do not back each other; and no rule names Muse from the machine alone, since it would name any of
    these agents Muse."""

    def judged(self, body):
        self.setUp()
        self.post(body, T0)
        judging.on_open(SID, T0 + 1000)
        verdict_class, name, reasons = self.row("verdict_class", "agent_name", "reasons")
        return verdict_class, name, {reason["id"] for reason in json.loads(reasons)}

    def test_a_person_there_stays_human(self):
        verdict_class, name, ids = self.judged(cloud_page(MUSE_UA, MUSE_BRANDS, MUSE_GPU, n_clicks=8, reason=False))
        self.assertLessEqual({"env.cloud.linux-swiftshader", "env.auto.chromium-only-brand", "env.soft-alone"}, ids)
        self.assertEqual((verdict_class, name), ("human", None))

    def test_an_automated_browser_there_is_not_named_muse(self):
        page = cloud_page(MUSE_UA, MUSE_BRANDS, MUSE_GPU, n_clicks=8, reason=False)
        page["x"][-2]["env"]["webdriver"] = True  # the env record: a browser automation drives
        verdict_class, name, ids = self.judged(page)
        self.assertIn("env.auto.webdriver", ids)
        self.assertEqual((verdict_class, name), ("agent", None))


if __name__ == "__main__":
    unittest.main()
