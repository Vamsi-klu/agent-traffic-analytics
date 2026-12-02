"""The Paths table's replay list, including old records, visit grouping and other session filters."""
import json
from unittest import mock

import visit_rows
from api_client import Client
from web_uploads import KEY, MINUTE_MS, T0, UA_MAC_CHROME, WebCase, page_record, upload
from agentcake import collect, edge_secret, edge_token, judging, space
from agentcake.api import answers, periods

CHECKOUT = "/demo/checkout"
DONE = "/demo/done"
SHOP = "https://shop.example.com"
NOW = T0 + 10 * MINUTE_MS
DAY_MS = 24 * 60 * MINUTE_MS
CLICK = "click"  # a raw input record's type
SPA_ROUTES = ("/pricing", "/signup", "/checkout", "/pricing")  # a single-page app's routes after "/"


class VisitedPaths(WebCase):
    def get(self, endpoint, **query):
        # The client's get() names its endpoint argument "path".
        with mock.patch.object(periods, "now_ms", return_value=NOW):
            answer = Client().send("GET", endpoint, b"", {}, query)
        self.assertEqual(answer.status, 200, answer.body)
        return answer.body

    def sessions(self, path, **query):
        return self.get("/api/sessions", path=path, **query)

    def record(self, number, *pages, verdict="human", name=None, start=None, **flags):
        tab = f"{number:032x}"
        for n, page in enumerate(pages):
            at = T0 + n * MINUTE_MS
            body = upload(0, at, tab=tab, pv=f"{n:032x}", page={}, url=SHOP + page)
            self.post(dict(body, bs=tab))
        self.judged(tab, start or T0 + number * 1000, verdict, name, **flags)
        return tab

    def judged(self, tab, start, verdict, name=None, origin="site", is_test=0):
        detail = json.dumps({"display_name": name}) if name else None
        self.con.execute(
            "UPDATE sessions SET start_ms=?, verdict_class=?, judged_ms=end_ms + 1, verdict_detail=?, "
            "origin=?, is_test=? WHERE id=?", (start, verdict, detail, origin, is_test, tab))
        visit_rows.refreshed(self.con)

    def session_ids(self, page):
        return [row["id"] for row in page["results"]]

    def test_paths_link_matches_dashboard_counts_and_finds_later_pages(self):
        complete = self.record(1, "/demo", CHECKOUT + "?step=2", DONE, verdict="mixed")
        left = self.record(2, "/demo", CHECKOUT, CHECKOUT, verdict="not_sure")
        direct = self.record(3, DONE)
        self.record(4, CHECKOUT, verdict="bot")
        self.record(5, CHECKOUT, start=T0 - 2 * DAY_MS)
        self.record(6, CHECKOUT, is_test=1)
        self.record(7, CHECKOUT, origin="other")
        self.record(8, CHECKOUT, verdict="excluded")
        rows = {row["path"]: row for row in self.get("/api/web", range="24h")["paths"]}
        for path, expected in ((CHECKOUT, [left, complete]), (DONE, [direct, complete])):
            with self.subTest(path=path):
                row = rows[path]
                page = self.sessions(path, range="24h")
                self.assertEqual(self.session_ids(page), expected)
                self.assertEqual(page["total"], row["agent"] + row["human"])
                self.assertEqual({key: page["counts"][key] for key in ("agent", "human")},
                                 {key: row[key] for key in ("agent", "human")})
                self.assertEqual(page["counts"]["bot"], 0)
        self.assertEqual(self.sessions(CHECKOUT + "?step=2")["total"], 0)
        self.assertEqual(self.session_ids(self.sessions(CHECKOUT, verdict="agent", range="24h")), [complete])
        self.assertEqual(self.session_ids(self.sessions(CHECKOUT, verdict="human", range="24h")), [left])

    def test_matching_counted_tabs_deduplicate_the_visit(self):
        first = self.record(1, "/demo", CHECKOUT, verdict="agent")
        second = self.record(2, CHECKOUT, verdict="agent")
        outside = self.record(3, "/demo")
        excluded = self.record(4, CHECKOUT, verdict="excluded")
        visit_rows.joined(self.con, first, [(first, None), (second, None)])
        visit_rows.joined(self.con, outside, [(outside, None), (excluded, None)])
        page = self.sessions(CHECKOUT)
        self.assertEqual(self.session_ids(page), [first])
        self.assertEqual(page["total"], 1)
        row = next(row for row in self.get("/api/web")["paths"] if row["path"] == CHECKOUT)
        self.assertEqual((row["agent"], row["page_views"]), (1, 2))

    def test_a_direct_filter_backfills_older_batches_and_landing_addresses(self):
        encoded = "/demo/order%2Fdetails"
        old = self.record(1, "/demo", encoded + "?from=cart")
        legacy = f"{2:032x}"
        self.post({"k": KEY, "s": legacy, "u": SHOP + encoded, "ua": UA_MAC_CHROME, "wd": False,
                   "e": [{"type": 3, "timestamp": T0, "data": {}}]})
        self.judged(legacy, T0, "human")
        self.con.execute("UPDATE session_web SET entry_t=NULL")
        self.con.execute("DELETE FROM web_paths")
        self.con.commit()
        self.assertEqual(set(self.session_ids(self.sessions(encoded))), {old, legacy})
        self.assertEqual(self.sessions("/demo/order/details")["total"], 0)

    def test_path_counts_and_pages_keep_agent_and_verdict_filters(self):
        older = self.record(1, "/demo", CHECKOUT, verdict="agent", name="Muse")
        newer = self.record(2, CHECKOUT, verdict="mixed", name="Muse")
        self.record(3, DONE, verdict="agent", name="Muse")
        self.record(4, CHECKOUT, verdict="agent", name="Comet")
        space._remove_replay(self.con, older, NOW)
        self.con.commit()
        query = {"agent": "Muse", "verdict": "agent"}
        with mock.patch.object(answers, "numbers", return_value={**answers.numbers(), "page_size": 1}):
            first = self.sessions(CHECKOUT, **query)
            self.assertIsNotNone(first["next"])
            second = self.sessions(CHECKOUT, cursor=first["next"], **query)
        self.assertEqual((self.session_ids(first), self.session_ids(second)), ([newer], [older]))
        self.assertIsNone(second["next"])
        self.assertEqual(first["total"], 2)
        self.assertEqual(first["counts"], {"all": 2, "human": 0, "agent": 2, "bot": 0,
                                          "agent_only": 1, "human_agent": 1, "thin": 0})
        self.assertEqual(second["counts"], first["counts"])
        self.assertEqual(set(first["agent_names"]), {"Muse", "Comet"})

    def test_spa_single_batch_routes_agree_across_overview_web_funnel_sessions_and_detail(self):
        tab, pv = f"{99:032x}", f"{199:032x}"
        body = upload(0, T0 + 4_500, tab=tab, pv=pv, activity=False, url=SHOP + "/pricing")
        body["bs"] = tab
        body["x"] = [
            {**page_record(T0), "p": "/"},
            {"t": T0 + 1_000, "ty": "path", "p": "/pricing"},
            {"t": T0 + 2_000, "ty": "path", "p": "/signup"},
            {"t": T0 + 3_000, "ty": "path", "p": "/checkout"},
            {"t": T0 + 4_000, "ty": "path", "p": "/pricing"},
        ]
        clicks = ((500, "#hero"), (1_500, "#plan"), (2_500, "#create"), (3_500, "#pay"), (4_200, "#compare"))
        body["r"] = [{"t": T0 + at, "ty": CLICK, "s": selector, "cx": 10, "cy": 10, "tr": 1} for at, selector in clicks]
        self.post(body)
        self.con.execute(
            "UPDATE sessions SET start_ms=?, verdict_class='human', judged_ms=end_ms + 1, "
            "first_action_ms=?, last_action_ms=?, model_version=? WHERE id=?",
            (T0, T0, T0 + 4_500, judging.model_version(), tab))
        visit_rows.refreshed(self.con)

        overview = self.get("/api/overview", range="all")
        self.assertEqual(overview["page_views"]["all"], 5)
        self.assertEqual(overview["pages_per_session"]["all"], 5.0)

        web = self.get("/api/web", range="all")
        checkout_row = next(row for row in web["paths"] if row["path"] == "/checkout")
        self.assertEqual((checkout_row["human"] + checkout_row["agent"], checkout_row["page_views"]), (1, 1))

        funnel = self.get("/api/funnel", range="all", step=["/", "/pricing", "/signup", "/checkout"])
        self.assertEqual([step["human"] + step["agent"] for step in funnel["steps"]], [1, 1, 1, 1])

        listed = self.sessions("/checkout", range="all")
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["results"][0]["pages"], 5)

        detail = self.get(f"/api/session/{tab}")
        self.assertEqual(detail["session"]["pages"], 5)
        self.assertEqual(len(detail["pages"]), 5)
        self.assertEqual([p["path"] for p in detail["pages"]], ["/", "/pricing", "/signup", "/checkout", "/pricing"])
        clicks = [a for a in detail["actions"] if not a["what"].startswith("Open ")]
        self.assertEqual([a["page"] for a in clicks], ["/", "/pricing", "/signup", "/checkout", "/pricing"])

    def test_a_single_page_apps_routes_are_no_unsigned_pages_for_the_server_middleware(self):
        """One page load the server middleware signed, then four routes of a single-page app: a route makes no page
        request, so the page the server could sign has its row, and the Server half table says no page lacks one."""
        tab, pv = f"{98:032x}", f"{198:032x}"
        body = upload(0, T0 + 4_500, tab=tab, pv=pv, url=SHOP + "/pricing")
        body["bs"] = tab
        body["x"] = [{**page_record(T0), "p": "/"}] + [{"t": T0 + 1_000 * n, "ty": "path", "p": path}
                                                     for n, path in enumerate(SPA_ROUTES, 1)]
        if not edge_secret.srv_secret():
            edge_secret.create_secret()
        body["st"] = edge_token.sign_payload(edge_secret.srv_secret(), {"v": 1, "id": "tok-spa", "t": T0, "p": "/"})
        with mock.patch.object(collect, "clock_ms", return_value=T0 + 5_000):  # the token is fresh when it arrives
            self.post(body)
        detail = self.get(f"/api/session/{tab}")
        self.assertEqual((detail["session"]["pages"], len(detail["server"]["pages"])), (5, 1))
        self.assertIsNone(detail["server"]["note"])

    def test_a_signed_page_whose_page_record_was_not_kept_still_counts_as_a_page_load(self):
        """Two page loads in one tab session: the first unsigned, the second signed by the server middleware, its page
        record not kept. Its signed server half shows that the second load happened, so one of the two has no row."""
        tab, unsigned, signed = f"{96:032x}", f"{195:032x}", f"{194:032x}"
        first = upload(0, T0, tab=tab, pv=unsigned, page={}, url=SHOP + "/")
        second = upload(0, T0 + 2_000, tab=tab, pv=signed, url=SHOP + "/checkout")  # no page record
        if not edge_secret.srv_secret():
            edge_secret.create_secret()
        second["st"] = edge_token.sign_payload(edge_secret.srv_secret(), {"v": 1, "id": "tok-lost", "t": T0 + 2_000,
                                                                          "p": "/checkout"})
        for body in (first, second):
            body["bs"] = tab
            with mock.patch.object(collect, "clock_ms", return_value=T0 + 5_000):
                self.post(body)
        detail = self.get(f"/api/session/{tab}")
        self.assertEqual(len(detail["server"]["pages"]), 1)
        self.assertEqual(detail["server"]["note"], answers.words()["server_half"]["some"].format(missing=1, pages=2))

    def test_page_loads_whose_page_records_were_not_kept_count_from_their_first_batches(self):
        """Two page loads whose page records the session did not keep (its env stream was full), the second signed:
        cake.js numbers a page view's batches from its load, so each first batch (seq 0) shows a load, and one of the
        two has no row."""
        tab, unsigned, signed = f"{95:032x}", f"{193:032x}", f"{192:032x}"
        first = upload(0, T0, tab=tab, pv=unsigned, url=SHOP + "/")
        second = upload(0, T0 + 2_000, tab=tab, pv=signed, url=SHOP + "/checkout")
        if not edge_secret.srv_secret():
            edge_secret.create_secret()
        second["st"] = edge_token.sign_payload(edge_secret.srv_secret(), {"v": 1, "id": "tok-full", "t": T0 + 2_000,
                                                                          "p": "/checkout"})
        for body in (first, second):
            body["bs"] = tab
            with mock.patch.object(collect, "clock_ms", return_value=T0 + 5_000):
                self.post(body)
        detail = self.get(f"/api/session/{tab}")
        self.assertEqual(len(detail["server"]["pages"]), 1)
        self.assertEqual(detail["server"]["note"], answers.words()["server_half"]["some"].format(missing=1, pages=2))

    def test_a_session_that_loaded_no_page_has_no_server_note(self):
        """The tab's session only went on with a page open before it began: no page request to sign, so the answer
        leaves the note out, and the page says that none of the session's page requests has the middleware's data."""
        tab, carried = f"{94:032x}", f"{191:032x}"
        body = upload(3, T0, tab=tab, pv=carried, url=SHOP + "/cart")
        body["x"], body["bs"] = [{"t": T0, "ty": "session", "why": "idle"}], tab
        with mock.patch.object(collect, "clock_ms", return_value=T0 + 5_000):
            self.post(body)
        detail = self.get(f"/api/session/{tab}")
        self.assertEqual((detail["server"]["pages"], detail["server"]["note"]), ([], None))

    def test_a_page_still_open_from_the_tabs_last_session_is_no_page_load_of_this_one(self):
        """The tab's session begins on a page that was open already (its page record went with the session before),
        then a page load the server middleware signed: this session loaded one page, and it has its row."""
        tab, carried, loaded = f"{97:032x}", f"{197:032x}", f"{196:032x}"
        open_already = upload(3, T0, tab=tab, pv=carried, url=SHOP + "/cart")
        signed = upload(0, T0 + 2_000, tab=tab, pv=loaded, page={}, url=SHOP + "/checkout")
        if not edge_secret.srv_secret():
            edge_secret.create_secret()
        signed["st"] = edge_token.sign_payload(edge_secret.srv_secret(), {"v": 1, "id": "tok-load", "t": T0 + 2_000,
                                                                          "p": "/checkout"})
        for body in (open_already, signed):
            body["bs"] = tab
            with mock.patch.object(collect, "clock_ms", return_value=T0 + 5_000):
                self.post(body)
        detail = self.get(f"/api/session/{tab}")
        self.assertEqual(len(detail["server"]["pages"]), 1)
        self.assertIsNone(detail["server"]["note"])
