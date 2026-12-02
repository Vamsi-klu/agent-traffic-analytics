"""Log-imported page requests fed into session evidence (agentcake.evidence).

    python3 -I -m unittest discover -s tests -p "test_evidence*.py" -v      (from the repository root)

Matched page requests stored by `agentcake logs import` become `nav.headers` for environment rules and server-half
User-Agent claims: recommended formats evaluate Sec-Fetch and Sec-CH-UA rules, `combined` and custom formats leave
unlogged headers unknown rather than false-positiving, legacy rows without `"logged"` fall back safely, and a
middleware token takes precedence over a matched log row on the same page view.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
TESTS = os.path.join(ROOT, "tests")
if TESTS not in sys.path:
    sys.path.insert(0, TESTS)

from agentcake import config, log_formats, log_match, logs  # noqa: E402
from test_evidence import CHROME, KEY, LB, OTHER, PV1, PV2, SID, T0, EvidenceCase, S, page_batch  # noqa: E402

HEADLESS_UA = CHROME.replace("Chrome/157.0.0.0", "HeadlessChrome/149.0.7827.55")
VISITOR_IP = "198.51.100.25"
REFERRER_RULE = "env.auto.referrer-on-direct-open"


class LogPageRequests(EvidenceCase):
    def setUp(self):
        super().setUp()
        config.save_user(site_key=KEY, disk_min_free_mb=0, public_listen="127.0.0.1:9", trust_lb=True)

    def open_visit(self, sid=SID, pv=PV1, n=1, at_ms=T0, ua=CHROME, token=None, env=None, signals=()):
        batch = page_batch(pv, n, at_ms, sid=sid, env={"userAgent": ua, "platform": "MacIntel",
                                                       "anyPointer": ["fine"], "maxTouchPoints": 0, **(env or {})},
                           token=token)
        batch["ua"] = ua
        batch["x"] += list(signals)
        self.post(batch, at_ms, public=True, **{"User-Agent": ua, LB["ip"]: VISITOR_IP})

    def import_log(self, fmt, records, missing=None):
        fields = {"missing": log_formats.named(fmt).missing() if missing is None else missing, "empty": []}
        counts = log_match.record(self.con, {"v": 1, "run": "r", "format": fmt, "fields": fields, "records": records},
                                  T0 + 5 * S, config.load_cfg())
        self.con.commit()
        self.assertEqual(counts["matched"], len(records), counts)

    def log_rec(self, at_ms=T0 - 500, ua=CHROME, **headers):
        return {"t": at_ms, "ip": VISITOR_IP, "m": "GET", "u": "/demo", "s": 200, "h": "shop.example", "sc": "https",
                "hd": {"user-agent": ua, **headers}}

    def test_recommended_formats_evaluate_cross_site_and_headless_ch_ua(self):
        for i, fmt in enumerate(("nginx-agentcake", "apache-agentcake", "caddy-json")):
            s1, s2, s3 = f"{i}1" * 16, f"{i}2" * 16, f"{i}3" * 16
            for sid, at, hd in (
                (s1, T0 + i * 60 * S, {"sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}),
                (s2, T0 + (i * 60 + 20) * S, {"sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document", "sec-fetch-user": "?1"}),
                (s3, T0 + (i * 60 + 40) * S, {"sec-fetch-site": "none", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document", "sec-ch-ua": '"HeadlessChrome";v="149"'}),
            ):
                self.open_visit(sid=sid, at_ms=at)
                self.import_log(fmt, [self.log_rec(at_ms=at - 500, **hd)])
            c1, c2, c3 = self.evidence(s1)[0], self.evidence(s2)[0], self.evidence(s3)[0]
            with self.subTest(format=fmt):
                self.assertEqual(c1["user_agents"]["server"], [CHROME])
                self.assertEqual({h.rule: h.half for h in c1["env"].hits}.get("env.ext.cross-site-landing"), "server")
                self.assertNotIn("env.ext.cross-site-landing", [h.rule for h in c2["env"].hits] + list(c2["env"].unknown))
                hit = next((h for h in c3["env"].hits if h.rule == "env.auto.headless-ua-server"), None)
                self.assertIsNotNone(hit)
                self.assertEqual((hit.strength, hit.half), ("hard", "server"))

    def test_combined_format_avoids_false_positives_and_catches_headless_ua(self):
        self.open_visit(sid=SID, at_ms=T0)
        self.import_log("combined", [self.log_rec(at_ms=T0 - 1000)])
        normal = self.evidence(SID)[0]
        self.assertEqual(normal["user_agents"]["server"], [CHROME])
        self.assertTrue({"env.ext.cross-site-landing", "env.auto.headless-ua-server"} <= set(normal["env"].unknown))
        self.assertEqual([h.rule for h in normal["env"].hits if h.half == "server"], [])
        self.open_visit(sid=OTHER, at_ms=T0 + 60 * S, ua=HEADLESS_UA)
        self.import_log("combined", [self.log_rec(at_ms=T0 + 59 * S, ua=HEADLESS_UA)])
        self.assertIn("env.auto.headless-ua-server", [h.rule for h in self.evidence(OTHER)[0]["env"].hits])

    def test_custom_nginx_format_tracks_logged_sec_fetch_user(self):
        base = '$remote_addr [$msec] "$request" $status "$http_user_agent" "$http_sec_fetch_site" "$http_sec_fetch_mode"'
        without_user = log_formats.from_nginx(base)
        with_user = log_formats.from_nginx(base + ' "$http_sec_fetch_user"')
        self.open_visit(sid=SID, at_ms=T0)
        rec1 = without_user.parse(f'{VISITOR_IP} [{(T0 - 500) / S:.3f}] "GET /demo HTTP/2.0" 200 "{CHROME}" "cross-site" "navigate"')
        self.import_log(without_user.name, [logs.to_json(rec1)], missing=without_user.missing())
        env1 = self.evidence(SID)[0]["env"]
        self.assertNotIn("env.ext.cross-site-landing", [h.rule for h in env1.hits])
        self.assertIn("env.ext.cross-site-landing", env1.unknown)
        self.open_visit(sid=OTHER, at_ms=T0 + 60 * S)
        rec2 = with_user.parse(f'{VISITOR_IP} [{(T0 + 59500) / S:.3f}] "GET /demo HTTP/2.0" 200 "{CHROME}" "cross-site" "navigate" "-"')
        self.import_log(with_user.name, [logs.to_json(rec2)], missing=with_user.missing())
        self.assertIn("env.ext.cross-site-landing", [h.rule for h in self.evidence(OTHER)[0]["env"].hits])

    def test_legacy_log_rows_without_logged_field(self):
        self.open_visit(sid=SID, at_ms=T0)
        self.open_visit(sid=OTHER, at_ms=T0 + 60 * S)
        self.con.execute("INSERT INTO requests(session_id, recv_ms, seq, pv, facts) VALUES(?,?,NULL,?,?)",
                         (SID, T0 - 500, PV1, json.dumps({"source": "log", "format": "nginx-agentcake",
                                                          "headers": [["user-agent", CHROME], ["sec-fetch-site", "cross-site"],
                                                                      ["sec-fetch-mode", "navigate"]]})))
        self.con.execute("INSERT INTO requests(session_id, recv_ms, seq, pv, facts) VALUES(?,?,NULL,?,?)",
                         (OTHER, T0 + 59500, PV1, json.dumps({"source": "log", "format": "nginx-custom",
                                                              "headers": [["user-agent", CHROME], ["sec-fetch-site", "cross-site"],
                                                                          ["sec-fetch-mode", "navigate"],
                                                                          ["sec-ch-ua", '"HeadlessChrome";v="149"']]})))
        self.con.commit()
        self.assertIn("env.ext.cross-site-landing", [h.rule for h in self.evidence(SID)[0]["env"].hits])
        env_custom = self.evidence(OTHER)[0]["env"]
        self.assertNotIn("env.ext.cross-site-landing", [h.rule for h in env_custom.hits])
        self.assertIn("env.ext.cross-site-landing", env_custom.unknown)
        self.assertIn("env.auto.headless-ua-server", [h.rule for h in env_custom.hits])

    def test_middleware_token_takes_precedence_over_log_row_per_page_view(self):
        token = self.token(T0, sf={"s": "none", "m": "navigate", "d": "document", "u": "?1"})
        self.open_visit(sid=SID, pv=PV1, n=1, at_ms=T0, token=token)
        self.open_visit(sid=SID, pv=PV2, n=2, at_ms=T0 + 10 * S)
        self.import_log("nginx-agentcake", [
            self.log_rec(at_ms=T0 - 500, **{"sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}),
            self.log_rec(at_ms=T0 + 9500, **{"sec-ch-ua": '"HeadlessChrome";v="149"', "sec-fetch-dest": "document"}),
        ])
        env = self.evidence(SID)[0]["env"]
        self.assertNotIn("env.ext.cross-site-landing", [h.rule for h in env.hits] + list(env.unknown))
        hit = next((h for h in env.hits if h.rule == "env.auto.headless-ua-server"), None)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.pages, (1,))

    def test_a_log_row_leaves_referrer_on_direct_open_unknown_as_no_log_records_sec_purpose(self):
        """A page a search engine prefetched or prerendered says none and keeps its referrer, but says Sec-Purpose.
        No log format records Sec-Purpose, so only the middleware's token, which keeps it, can decide the rule."""
        searched = {"referringDomain": "search.example",
                    "uaData": {"brands": [{"brand": "Google Chrome", "version": "157"}], "mobile": False}}
        delivery = [{"t": T0 + 6, "ty": "auto", "docInterception": {"deliveryType": ""}}]
        direct = {"sec-fetch-site": "none", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}
        self.open_visit(sid=SID, at_ms=T0, env=searched, signals=delivery)
        self.import_log("nginx-agentcake", [self.log_rec(at_ms=T0 - 500, **direct)])
        logged = self.evidence(SID)[0]["env"]
        self.assertNotIn(REFERRER_RULE, [h.rule for h in logged.hits])
        self.assertIn(REFERRER_RULE, logged.unknown)
        token = self.token(T0 + 60 * S, sf={"s": "none", "m": "navigate", "d": "document"})
        self.open_visit(sid=OTHER, at_ms=T0 + 60 * S, token=token, env=searched, signals=delivery)
        self.assertIn(REFERRER_RULE, [h.rule for h in self.evidence(OTHER)[0]["env"].hits])


if __name__ == "__main__":
    unittest.main()
