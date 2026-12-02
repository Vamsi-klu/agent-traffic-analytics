"""The cohort table (agentcake/evaluation/recorded_cohorts.py) on made-up session rows with known answers.

    python3 -I -m unittest discover -s tests -v
"""
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from agentcake import datafiles  # noqa: E402
from agentcake.evaluation import recorded_cohorts, scoring  # noqa: E402

COHORTS = datafiles.load("data/eval.json")["recorded"]["mode_cohorts"]
LIMIT_S = 3
ANTIGRAVITY = "antigravity-browser"
GROK_BOT = "grok-bot"


def row(id_, label, truth, mode, verdict, name=None):
    return {"id": id_, "group": label, "truth": {"class": truth, "mode": mode}, "class": verdict, "name": name}


def stored(id_, truth, verdict, name=None):
    """A CAKE_HOME session labelled with --truth-goal: its line names a case and a group, no task."""
    case = "T3" if truth == "agent" else "T5"
    return {"id": id_, "group": GROK_BOT, "truth": {"class": truth, "case": case, "group": GROK_BOT},
            "class": verdict, "name": name}


def marked(verdict, errors):
    """A hand-off session's row as takeovers.session_row() gives it; errors None: the session has no timeline."""
    view = None if errors is None else {**scoring.action_scores(["agent", "human"], ["agent", "human"]),
                                        "handoff_errors_s": errors, "handoffs_extra": 0}
    return {"class": verdict, "true_handoffs": 1 if errors is None else len(errors), "verdict": view}


class RecordingCohorts(unittest.TestCase):
    def test_a_session_counts_as_named_when_judged_agent_or_mixed_with_the_expected_name(self):
        outcomes = [("agent", ANTIGRAVITY), ("mixed", ANTIGRAVITY), ("agent", "other-agent"), ("human", None),
                    ("too_little_data", None)]
        rows = [row(i, "agy", "agent", "act", verdict, name) for i, (verdict, name) in enumerate(outcomes)]
        cells = recorded_cohorts.build(rows, {}, COHORTS, LIMIT_S)
        self.assertEqual(cells, [{"label": "agy", "mode": "act", "truth": "agent", "sessions": 5,
                                  "classes": {"agent": 2, "mixed": 1, "human": 1, "too_little_data": 1},
                                  "expected_name": ANTIGRAVITY, "named_agent_or_mixed": 2}])
        self.assertIn("| agy | act | agent | 5 | 2 | 1 | 1 | 2/5 (`antigravity-browser`) | — | — |",
                      recorded_cohorts.markdown(cells, LIMIT_S))

    def test_each_task_has_its_own_line_and_a_clean_recording_has_none(self):
        rows = [row(1, "agy", "agent", "act", "agent", ANTIGRAVITY),
                row(2, "agy", "agent", "read", "too_little_data"),
                row(3, "agy-human", "human", None, "human")]
        lines = recorded_cohorts.markdown(recorded_cohorts.build(rows, {}, COHORTS, LIMIT_S), LIMIT_S)
        self.assertIn("| agy | act | agent | 1 | 1 | 0 | 0 | 1/1 (`antigravity-browser`) | — | — |", lines)
        self.assertIn("| agy | read | agent | 1 | 0 | 0 | 1 | 0/1 (`antigravity-browser`) | — | — |", lines)
        self.assertIn("| agy-human | — | human | 1 | 0 | 0 | 0 | — | — | — |", lines)

    def test_other_labels_and_answers_the_cohort_does_not_count_are_left_out(self):
        rows = [row(1, "codex", "agent", "act", "agent"), row(2, "agy", "human", None, "human"),
                row(3, "agy-human", "agent", "act", "agent"), stored(4, "human", "human")]
        self.assertEqual(recorded_cohorts.build(rows, {}, COHORTS, LIMIT_S), [])
        self.assertEqual(recorded_cohorts.markdown([], LIMIT_S), [])

    def test_hand_offs_count_the_misses_also_in_sessions_without_a_timeline(self):
        rows = [row(i, "agy", "mixed", "act", verdict)
                for i, verdict in enumerate(("mixed", "mixed", "agent", "too_little_data"))]
        handoffs = {0: marked("mixed", [2.0]), 1: marked("mixed", [5.0]), 2: marked("agent", [None]),
                    3: marked("too_little_data", None), "other": marked("mixed", [0.0])}
        cell, = recorded_cohorts.build(rows, handoffs, COHORTS, LIMIT_S)
        self.assertEqual(cell["handoffs"], {"true": 4, "within_limit": 1, "a5_samples": 2, "a5_median_s": 3.5})
        self.assertIn("| agy | act | mixed | 4 | 1 | 2 | 1 | — | 1/4 | 3.5 s (2) |",
                      recorded_cohorts.markdown([cell], LIMIT_S))


class CakeHomeSessions(unittest.TestCase):
    """A CAKE_HOME's labelled sessions count by their line's group, as Grok Bot's visits do."""

    def test_grok_bot_visits_count_with_the_expected_name_and_too_little_data_included(self):
        visits = [stored(0, "agent", "agent", GROK_BOT), stored(1, "agent", "mixed", GROK_BOT),
                  stored(2, "agent", "agent", "other-agent"), stored(3, "agent", "too_little_data"),
                  stored(4, "mixed", "mixed", GROK_BOT), row(5, "different-group", "agent", None, "agent")]
        cells = recorded_cohorts.build(visits, {4: marked("mixed", [1.5])}, COHORTS, LIMIT_S)
        self.assertEqual(cells, [{"label": GROK_BOT, "mode": None, "truth": "agent", "sessions": 4,
                                  "classes": {"agent": 2, "mixed": 1, "too_little_data": 1},
                                  "expected_name": GROK_BOT, "named_agent_or_mixed": 2},
                                 {"label": GROK_BOT, "mode": None, "truth": "mixed", "sessions": 1,
                                  "classes": {"mixed": 1},
                                  "handoffs": {"true": 1, "within_limit": 1, "a5_samples": 1, "a5_median_s": 1.5}}])
        lines = recorded_cohorts.markdown(cells, LIMIT_S)
        self.assertIn("| grok-bot | — | agent | 4 | 2 | 1 | 1 | 2/4 (`grok-bot`) | — | — |", lines)
        self.assertIn("| grok-bot | — | mixed | 1 | 0 | 1 | 0 | — | 1/1 | 1.5 s (1) |", lines)

    def test_a5_reads_the_sessions_judged_human_and_agent_and_a_miss_is_over_the_limit(self):
        visits = [stored(i, "mixed", verdict, GROK_BOT)
                  for i, verdict in enumerate(("mixed", "mixed", "agent", "too_little_data"))]
        handoffs = {0: marked("mixed", [1.5]), 1: marked("mixed", [None]), 2: marked("agent", [None]),
                    3: marked("too_little_data", None)}
        cell, = recorded_cohorts.build(visits, handoffs, COHORTS, LIMIT_S)
        self.assertEqual(cell["handoffs"], {"true": 4, "within_limit": 1, "a5_samples": 2, "a5_median_s": None})
        self.assertIn("| grok-bot | — | mixed | 4 | 1 | 2 | 1 | — | 1/4 | over the limit (2) |",
                      recorded_cohorts.markdown([cell], LIMIT_S))


if __name__ == "__main__":
    unittest.main()
