"""The agents the API names, with the parts of their labels: /api/sessions, /api/session/<id>, /api/overview and
/api/web give, beside an agent's label, its operator (the company whose published agent range the visit came from,
when no name fits) and its form (what the label writes after the name, the operator or Unnamed), so the pages never
take a label apart. The session list's agent filter picks a label, as the dashboard counts it: a product that comes in
more than one form one form at a time, each by its own count; a product's name still picks all of its forms.

    python3 -I -m unittest discover -s tests -p test_api_agent_labels.py -v      (from the AgentCake folder)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import visit_rows  # noqa: E402
from test_api_tabs import CLAUDE, FIRST, SECOND, T0, VISIT, TabsCase, click  # noqa: E402
from test_judging import S  # noqa: E402
from agentcake.detect.verdict_text import agent_label  # noqa: E402

MUSE = {"display_name": "Muse", "name_certainty": "likely", "kind": "cloud-agent"}
MUSE_CLOUD, MUSE_EXTENSION = dict(MUSE, form="cloud_browser"), dict(MUSE, form="extension")
OPENAI = {"display_name": None, "category": "infrastructure", "operator": "OpenAI", "form": None}
OPENAI_CLOUD = dict(OPENAI, form="cloud_browser")
AUTOMATED = {"display_name": None, "category": "automated"}
NOTHING_MORE = {"display_name": None, "category": "local_agent"}
# each agent's (operator, form): a named agent has no operator, and a form only when its product comes in more than one
PARTS = ((MUSE_CLOUD, (None, "cloud_browser")), (OPENAI_CLOUD, ("OpenAI", "cloud_browser")), (OPENAI, ("OpenAI", None)),
         (AUTOMATED, (None, "automated")), (NOTHING_MORE, (None, None)), (dict(CLAUDE, form="extension"), (None, None)))


class LabelsCase(TabsCase):
    def sessions(self, *details):
        """A session of one tab for each detail, an Agent session its agent acted in, a minute apart."""
        for index, detail in enumerate(details):
            sid, start = f"{index + 1:032x}", T0 + index * 60 * S
            self.tab(sid, start, "/", [click(start + S), click(start + 4 * S)])
            self.judged(sid, "agent", detail, runs=[(start, start + 5 * S, "agent")])
        visit_rows.alone(self.con)
        visit_rows.refreshed(self.con)  # the collector made each its session as it arrived: its class is the tab's now

    def expected(self):
        return {agent_label(detail): parts for detail, parts in PARTS}


class Parts(LabelsCase):
    def test_each_row_of_the_session_list_gives_its_agents_operator_and_form(self):
        self.sessions(*(detail for detail, _ in PARTS))
        rows = self.get("/api/sessions", "sessions")["results"]
        self.assertEqual({row["agent_label"]: (row["agent_operator"], row["agent_form"]) for row in rows}, self.expected())

    def test_the_dashboards_agents_and_top_agents_give_them_too(self):
        self.sessions(*(detail for detail, _ in PARTS))
        seen = self.get("/api/overview", "overview")["agents_seen"]
        self.assertEqual({agent["label"]: (agent["operator"], agent["form"]) for agent in seen}, self.expected())
        top = self.get("/api/web", "web")["agents"]
        self.assertEqual({agent["label"]: (agent["operator"], agent["form"]) for agent in top}, self.expected())

    def test_a_session_page_its_tabs_and_its_agents_give_them_too(self):
        self.tab(FIRST, T0, "/", [click(T0 + S)])
        self.tab(SECOND, T0 + 20 * S, "/shop", [click(T0 + 22 * S)])
        self.judged(FIRST, "agent", OPENAI_CLOUD, runs=[(T0, T0 + 2 * S, "agent")])
        self.judged(SECOND, "agent", AUTOMATED, runs=[(T0 + 20 * S, T0 + 23 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        both = [("OpenAI", "cloud_browser"), (None, "automated")]
        self.assertEqual([(tab["agent_operator"], tab["agent_form"]) for tab in detail["tabs"]], both)
        self.assertEqual([(agent["operator"], agent["form"]) for agent in detail["session"]["agents"]], both)
        session, by_label = detail["session"], {tab["agent_label"]: (tab["agent_operator"], tab["agent_form"]) for tab in detail["tabs"]}
        self.assertEqual((session["agent_operator"], session["agent_form"]), by_label[session["agent_label"]],
                         "the parts of the agent its verdict names")


class AcrossTabs(LabelsCase):
    def test_two_agents_in_two_tabs_are_both_named_and_each_counts_the_session(self):
        self.two_tabs()
        self.judged(FIRST, "agent", AUTOMATED)
        self.judged(SECOND, "agent", CLAUDE)
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        row = self.get("/api/sessions", "sessions")["results"][0]
        claude = {"name": "Claude in Chrome", "label": "Claude in Chrome", "category": None, "operator": None, "form": None}
        automated = {"name": None, "label": agent_label(AUTOMATED), "category": "automated", "operator": None,
                     "form": "automated"}
        self.assertEqual(row["agents"], [dict(claude, certainty="likely"), dict(automated, certainty=None)])
        self.assertEqual(row["agent"], "Claude in Chrome", "a named agent first")
        seen = self.get("/api/overview", "overview")["agents_seen"]
        self.assertEqual(sorted(seen, key=lambda agent: agent["label"]), [dict(claude, sessions=1), dict(automated, sessions=1)])


class AgentFilter(LabelsCase):
    def test_it_lists_each_named_agents_label_by_its_own_count(self):
        self.sessions(MUSE_CLOUD, MUSE_EXTENSION, MUSE_EXTENSION, MUSE_EXTENSION, CLAUDE, CLAUDE, *[AUTOMATED] * 4)
        self.assertEqual(self.get("/api/sessions", "sessions")["agent_names"],
                         [agent_label(MUSE_EXTENSION), "Claude in Chrome", agent_label(MUSE_CLOUD)])

    def test_a_label_picks_that_form_and_a_products_name_all_of_its_forms(self):
        self.sessions(MUSE_CLOUD, MUSE_EXTENSION, MUSE_EXTENSION, CLAUDE)
        for agent, total in ((agent_label(MUSE_CLOUD), 1), (agent_label(MUSE_EXTENSION), 2), ("Muse", 3),
                             ("Claude in Chrome", 1)):
            self.assertEqual(self.get("/api/sessions", "sessions", agent=agent)["total"], total, agent)

    def test_a_label_no_name_fits_picks_none_as_none_is_offered(self):
        self.sessions(AUTOMATED, CLAUDE)
        self.assertEqual(self.get("/api/sessions", "sessions", agent=agent_label(AUTOMATED))["total"], 0)


if __name__ == "__main__":
    unittest.main()
