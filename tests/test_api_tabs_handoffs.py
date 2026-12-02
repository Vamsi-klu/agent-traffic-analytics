"""The hand-offs between the tabs of one session in GET /api/session/<id> (session_tabs.py): where the actor changes from
one tab to another, on the tab the new actor acts in, beside each tab's own judge's hand-offs within it.

    python3 -I -m unittest discover -s tests -p test_api_tabs_handoffs.py -v      (from the AgentCake folder)

Recorded as test_api_tabs.py records its sessions (through collect, joined as the collector joins them, the verdicts and
runs a judge leaves).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import visit_rows  # noqa: E402
from test_api_tabs import CLAUDE, FIRST, SECOND, THIRD, T0, VISIT, TabsCase, click  # noqa: E402
from test_judging import S  # noqa: E402


class CrossTabHandOffs(TabsCase):
    def judged(self, sid, verdict_class, detail=None, runs=()):
        self.con.execute("DELETE FROM segments WHERE session_id=?", (sid,))  # the runs below are the judge's only
        super().judged(sid, verdict_class, detail, runs)

    def test_the_way_back_to_a_tab_whose_run_holds_another_tabs_run_is_marked(self):
        """A human acts in the first tab from 0 to 24 s; an agent acts in the second from 8 to 12 s, inside the human's
        run. The agent takes over at 8 s, and the human again at 20 s, the first action after the agent's run."""
        self.tab(FIRST, T0, "/", [click(T0), click(T0 + 4 * S), click(T0 + 20 * S), click(T0 + 24 * S)])
        self.tab(SECOND, T0 + 8 * S, "/shop", [click(T0 + 8 * S), click(T0 + 12 * S)])
        self.judged(FIRST, "human", runs=[(T0, T0 + 24 * S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 8 * S, T0 + 12 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        self.assertEqual(sorted(detail["timeline"]["handoffs"], key=lambda handoff: handoff["at_ms"]),
                         [{"at_ms": 8 * S, "to": "agent"}, {"at_ms": 20 * S, "to": "human"}])
        self.assertEqual([tab["handoffs"] for tab in detail["tabs"]],
                         [[{"at_ms": 20 * S, "to": "human"}], [{"at_ms": 8 * S, "to": "agent"}]])
        self.assertEqual(detail["title"], "A human, then Claude in Chrome, then the human again")

    def test_actions_while_another_tabs_run_goes_on_are_no_hand_off(self):
        """The human keeps acting in the first tab while the agent's run in the second goes on: one hand-off, at the
        agent's run, as before; acting side by side is no change of hands."""
        self.tab(FIRST, T0, "/", [click(T0), click(T0 + 4 * S), click(T0 + 10 * S), click(T0 + 11 * S)])
        self.tab(SECOND, T0 + 8 * S, "/shop", [click(T0 + 8 * S), click(T0 + 12 * S), click(T0 + 16 * S)])
        self.judged(FIRST, "human", runs=[(T0, T0 + 11 * S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 8 * S, T0 + 16 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 8 * S, "to": "agent"}])

    def test_the_same_agent_acting_in_a_third_tab_keeps_the_run_that_took_over_going(self):
        """An agent's run in the third tab (0 to 12 s), a human's in the first (2 to 30 s), the agent's in the second
        (8 to 24 s). The agent's click in the third tab at 12 s does not end its run in the second: the human's click
        at 16 s is side by side with it, and the human takes back over at 28 s."""
        self.tab(THIRD, T0, "/", [click(T0), click(T0 + 6 * S), click(T0 + 12 * S)])
        self.tab(FIRST, T0 + 2 * S, "/", [click(T0 + 2 * S), click(T0 + 16 * S), click(T0 + 28 * S)])
        self.tab(SECOND, T0 + 8 * S, "/shop", [click(T0 + 8 * S), click(T0 + 20 * S), click(T0 + 24 * S)])
        self.judged(THIRD, "agent", CLAUDE, runs=[(T0, T0 + 12 * S, "agent")])
        self.judged(FIRST, "human", runs=[(T0 + 2 * S, T0 + 30 * S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 8 * S, T0 + 24 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(THIRD, "w3"), (FIRST, "w1"), (SECOND, "w2")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        self.assertEqual(sorted((h["at_ms"], h["to"]) for h in detail["timeline"]["handoffs"]),
                         [(2 * S, "human"), (8 * S, "agent"), (28 * S, "human")])

    def test_a_change_within_one_tab_is_marked_once(self):
        """The human acts in the second tab until 7 s and in the first from 1 to 4 s; the agent takes the first tab over
        at 10 s, which its own judge marks. The human's last click in the other tab makes no second mark of it."""
        self.tab(SECOND, T0, "/shop", [click(T0), click(T0 + 7 * S)])
        self.tab(FIRST, T0 + 1 * S, "/", [click(T0 + 1 * S), click(T0 + 4 * S), click(T0 + 10 * S), click(T0 + 14 * S)])
        self.judged(SECOND, "human", runs=[(T0, T0 + 7 * S, "human")])
        self.judged(FIRST, "mixed", dict(CLAUDE, handoffs=[{"t": T0 + 10 * S, "to": "agent"}]),
                    runs=[(T0 + 1 * S, T0 + 4 * S, "human"), (T0 + 10 * S, T0 + 14 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(SECOND, "w2"), (FIRST, "w1")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        first = next(tab for tab in detail["tabs"] if tab["id"] == FIRST)
        self.assertEqual(first["handoffs"], [{"at_ms": 10 * S, "to": "agent"}])
        self.assertEqual(detail["timeline"]["handoffs"].count({"at_ms": 10 * S, "to": "agent"}), 1)

    def test_an_actors_run_in_another_tab_keeps_it_acting_when_the_turn_moves(self):
        """The agent acts in the first tab from 0 to 30 s and in the third from 8 to 12 s; a human in the second from 2
        to 24 s. When the agent's run in the third tab ends, its run in the first goes on: the human's click at 16 s
        is side by side with it, no hand-off."""
        self.tab(FIRST, T0, "/", [click(T0), click(T0 + 20 * S), click(T0 + 30 * S)])
        self.tab(SECOND, T0 + 2 * S, "/shop", [click(T0 + 2 * S), click(T0 + 16 * S), click(T0 + 24 * S)])
        self.tab(THIRD, T0 + 8 * S, "/cart", [click(T0 + 8 * S), click(T0 + 12 * S)])
        self.judged(FIRST, "agent", CLAUDE, runs=[(T0, T0 + 30 * S, "agent")])
        self.judged(SECOND, "human", runs=[(T0 + 2 * S, T0 + 24 * S, "human")])
        self.judged(THIRD, "agent", CLAUDE, runs=[(T0 + 8 * S, T0 + 12 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2"), (THIRD, "w3")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        self.assertEqual(sorted((h["at_ms"], h["to"]) for h in detail["timeline"]["handoffs"]),
                         [(2 * S, "human"), (8 * S, "agent")])

    def test_a_change_within_one_tab_is_its_own_judges_even_when_another_tab_began_a_run_since(self):
        """The human acts in the first tab from 0 to 4 s and in the second from 1 to 3 s (a run begun after the first
        tab's); the first tab's judge marks the agent at 10 s. That change is the first tab's own: one mark."""
        self.tab(FIRST, T0, "/", [click(T0), click(T0 + 4 * S), click(T0 + 10 * S), click(T0 + 14 * S)])
        self.tab(SECOND, T0 + 1 * S, "/shop", [click(T0 + 1 * S), click(T0 + 3 * S)])
        self.judged(FIRST, "mixed", dict(CLAUDE, handoffs=[{"t": T0 + 10 * S, "to": "agent"}]),
                    runs=[(T0, T0 + 4 * S, "human"), (T0 + 10 * S, T0 + 14 * S, "agent")])
        self.judged(SECOND, "human", runs=[(T0 + 1 * S, T0 + 3 * S, "human")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 10 * S, "to": "agent"}])

    def test_a_return_after_the_tabs_last_run_is_told_in_the_title(self):
        """The human's tab has one run (0 to 4 s) and a click at 20 s outside it, after Claude's run in the other tab
        (8 to 12 s): the timeline marks the human again at 20 s, and the title tells it."""
        self.tab(FIRST, T0, "/", [click(T0), click(T0 + 4 * S), click(T0 + 20 * S)])
        self.tab(SECOND, T0 + 8 * S, "/shop", [click(T0 + 8 * S), click(T0 + 12 * S)])
        self.judged(FIRST, "human", runs=[(T0, T0 + 4 * S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 8 * S, T0 + 12 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        self.assertEqual(sorted((h["at_ms"], h["to"]) for h in detail["timeline"]["handoffs"]),
                         [(8 * S, "agent"), (20 * S, "human")])
        self.assertEqual(detail["title"], "A human, then Claude in Chrome, then the human again")

    def test_a_return_at_a_run_start_is_told_in_the_title(self):
        """The human's tab has two runs (0 to 4 s and 20 to 24 s) with an unsure stretch between, which the title joins
        into one turn; Claude acts in the other tab from 8 to 12 s. The human's second run takes the turn back at 20 s,
        and the title tells it."""
        self.tab(FIRST, T0, "/", [click(T0), click(T0 + 4 * S), click(T0 + 20 * S), click(T0 + 24 * S)])
        self.tab(SECOND, T0 + 8 * S, "/shop", [click(T0 + 8 * S), click(T0 + 12 * S)])
        self.judged(FIRST, "human", runs=[(T0, T0 + 4 * S, "human"), (T0 + 5 * S, T0 + 7 * S, "unsure"),
                                          (T0 + 20 * S, T0 + 24 * S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 8 * S, T0 + 12 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        self.assertEqual(sorted((h["at_ms"], h["to"]) for h in detail["timeline"]["handoffs"]),
                         [(8 * S, "agent"), (20 * S, "human")])
        self.assertEqual(detail["title"], "A human, then Claude in Chrome, then the human again")

    def test_a_tabs_own_change_counts_from_its_judges_moment(self):
        """The first tab's judge hands over to the human at 5 s, in the unsure stretch before the human's run (7 s);
        the agent's run in the second tab ended at 4 s. One hand-off to the human, the judge's, at 5 s."""
        self.tab(FIRST, T0, "/", [click(T0), click(T0 + 2 * S), click(T0 + 7 * S), click(T0 + 12 * S)])
        self.tab(SECOND, T0 + 3 * S, "/shop", [click(T0 + 3 * S), click(T0 + 4 * S)])
        self.judged(FIRST, "mixed", dict(CLAUDE, handoffs=[{"t": T0 + 5 * S, "to": "human"}]),
                    runs=[(T0, T0 + 2 * S, "agent"), (T0 + 2.5 * S, T0 + 6 * S, "unsure"),
                          (T0 + 7 * S, T0 + 12 * S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 3 * S, T0 + 4 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 5 * S, "to": "human"}])

    def test_no_cross_tab_hand_off_comes_before_a_tabs_own_change(self):
        """The human acts in the first tab (0 to 20 s); in the second, the judge hands over from the human (1 to 2 s) to
        the agent at 15 s, in a run that begins at 12 s with the pointer only; a third tab's human run begins at 13 s.
        The agent's turn begins at 15 s: the human's run at 13 s takes nothing over, and the human's click at 20 s,
        after the agent's run, takes the turn back."""
        self.tab(FIRST, T0, "/", [click(T0), click(T0 + 5 * S), click(T0 + 20 * S)])
        self.tab(SECOND, T0 + 1 * S, "/shop", [click(T0 + 1 * S), click(T0 + 2 * S), click(T0 + 15 * S)])
        self.tab(THIRD, T0 + 13 * S, "/cart", [click(T0 + 13 * S), click(T0 + 16 * S)])
        self.judged(FIRST, "human", runs=[(T0, T0 + 20 * S, "human")])
        self.judged(SECOND, "mixed", dict(CLAUDE, handoffs=[{"t": T0 + 15 * S, "to": "agent"}]),
                    runs=[(T0 + 1 * S, T0 + 2 * S, "human"), (T0 + 12 * S, T0 + 18 * S, "agent")])
        self.judged(THIRD, "human", runs=[(T0 + 13 * S, T0 + 16 * S, "human")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2"), (THIRD, "w3")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        self.assertEqual(sorted((h["at_ms"], h["to"]) for h in detail["timeline"]["handoffs"]),
                         [(15 * S, "agent"), (20 * S, "human")])

    def test_a_pointer_only_run_is_no_turn_of_its_tab(self):
        """The first tab's agent run at 10 s only moved the pointer (its judge tells no turn there); its next agent run
        begins at 29.9 s and the judge marks the agent at its first click, 30 s. The human acts in the second tab from
        22 to 27 s meanwhile. One mark: the judge's, at 30 s."""
        self.tab(FIRST, T0, "/", [click(T0), click(T0 + 6 * S), click(T0 + 30 * S), click(T0 + 32 * S)])
        self.tab(SECOND, T0 + 22 * S, "/shop", [click(T0 + 22 * S), click(T0 + 27 * S)])
        self.judged(FIRST, "mixed", dict(CLAUDE, handoffs=[{"t": T0 + 30 * S, "to": "agent"}]),
                    runs=[(T0, T0 + 6 * S, "human"), (T0 + 10 * S, T0 + 10.5 * S, "agent"),
                          (T0 + 18 * S, T0 + 19 * S, "unsure"), (T0 + 29.9 * S, T0 + 33 * S, "agent")])
        self.judged(SECOND, "human", runs=[(T0 + 22 * S, T0 + 27 * S, "human")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 30 * S, "to": "agent"}])

    def test_a_tabs_own_change_keeps_its_judges_fraction_of_a_millisecond(self):
        """cake.js times to a tenth of a millisecond: the first tab's judge hands over to the agent at 10,000.8 ms, the
        second tab's human run begins at 10,000.4 ms, before it. The agent's turn goes on beside the human's clicks
        until its run ends; the human takes it back at 16 s."""
        self.tab(FIRST, T0, "/", [click(T0), click(T0 + 6_000), click(T0 + 10_000.8), click(T0 + 12_000),
                                  click(T0 + 14_000)])
        self.tab(SECOND, T0 + 10_000.4, "/shop", [click(T0 + 11_000), click(T0 + 16_000)])
        self.judged(FIRST, "mixed", dict(CLAUDE, handoffs=[{"t": T0 + 10_000.8, "to": "agent"}]),
                    runs=[(T0, T0 + 6_000, "human"), (T0 + 10_000.8, T0 + 14_000, "agent")])
        self.judged(SECOND, "human", runs=[(T0 + 10_000.4, T0 + 16_000, "human")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        self.assertEqual(sorted((h["at_ms"], h["to"]) for h in detail["timeline"]["handoffs"]),
                         [(10_000, "agent"), (16_000, "human")])

    def test_a_raw_record_whose_type_is_not_text_takes_no_part_in_who_to_follow(self):
        """A record a client other than cake.js sent with a list for its ty (the collector keeps any record with a
        time): the session of two tabs still opens."""
        self.tab(FIRST, T0, "/", [click(T0), {"t": T0 + 2 * S, "ty": ["click"]}, click(T0 + 4 * S)])
        self.tab(SECOND, T0 + 8 * S, "/shop", [click(T0 + 8 * S)])
        self.judged(FIRST, "human", runs=[(T0, T0 + 4 * S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 8 * S, T0 + 8 * S, "agent")])
        visit_rows.joined(self.con, VISIT, [(FIRST, "w1"), (SECOND, "w2")])
        detail = self.get(f"/api/session/{VISIT}", "session")
        self.assertEqual([action["at_ms"] for action in detail["actions"] if action["tab"] == 1 and
                          not action["what"].startswith("Open ")], [0, 4 * S])


if __name__ == "__main__":
    unittest.main()
