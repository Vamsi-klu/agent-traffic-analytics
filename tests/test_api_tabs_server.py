"""The Server half table of a session of more than one tab in GET /api/session/<id> (session_tabs.py): its rows are every
tab's, and its note compares them with the page loads of all its tabs, a page a tab only resumed being none.

    python3 -I -m unittest discover -s tests -p test_api_tabs_server.py -v      (from the AgentCake folder)

Recorded as test_api_tabs.py records its sessions (through collect, joined as the collector joins them, the verdicts a
judge leaves), with a token the server middleware signed.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import visit_rows  # noqa: E402
from test_api_tabs import FIRST, SECOND, SHOP, T0, VISIT, TabsCase, click, page_record, replay_events  # noqa: E402
from test_judging import CHROME, KEY, S  # noqa: E402
from agentcake import edge_secret, edge_token  # noqa: E402


class ServerHalf(TabsCase):
    def test_a_tab_that_only_resumed_an_open_page_brought_no_page_load(self):
        """The first tab's session began on a page that was open already (cake.js's session record on it; its page
        record went with the session before); the second tab loaded one page, which the server middleware signed. The
        session made one page request, and it has its row."""
        if not edge_secret.srv_secret():
            edge_secret.create_secret()
        self.post({"v": 1, "k": KEY, "s": FIRST, "pv": FIRST[:16] + "0" * 16, "seq": 3, "t": T0, "u": SHOP + "/cart",
                   "why": "timer", "ua": CHROME, "wd": False, "e": [], "r": [click(T0 + 1 * S)],
                   "x": [{"t": T0, "ty": "session", "why": "idle"}]}, T0 + 2 * S)
        token = edge_token.sign_payload(edge_secret.srv_secret(), {"v": 1, "id": "tok-shop", "t": T0 + 5 * S,
                                                                   "p": "/shop"})
        self.post({"v": 1, "k": KEY, "s": SECOND, "pv": SECOND[:16] + "0" * 16, "seq": 0, "t": T0 + 5 * S,
                   "u": SHOP + "/shop", "why": "timer", "ua": CHROME, "wd": False, "st": token,
                   "e": replay_events(T0 + 5 * S, "/shop"), "r": [click(T0 + 10 * S)],
                   "x": [page_record(T0 + 5 * S, "/shop")]}, T0 + 11 * S)
        self.judged(FIRST, "human", runs=[(T0, T0 + 1 * S, "human")])
        self.judged(SECOND, "human", runs=[(T0 + 5 * S, T0 + 10 * S, "human")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        self.assertEqual(len(detail["server"]["pages"]), 1)
        self.assertIsNone(detail["server"]["note"])


if __name__ == "__main__":
    unittest.main()
