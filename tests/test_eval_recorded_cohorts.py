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
from agentcake.evaluation import recorded_cohorts  # noqa: E402

COHORTS = datafiles.load("data/eval.json")["recorded"]["mode_cohorts"]
LIMIT_S = 3
ANTIGRAVITY = "antigravity-browser"


def row(id_, label, truth, mode, verdict, name=None):
    return {"id": id_, "group": label, "truth": {"class": truth, "mode": mode}, "class": verdict, "name": name}


class RecordingCohorts(unittest.TestCase):
    def test_a_session_counts_as_named_when_judged_agent_or_mixed_with_the_expected_name(self):
        outcomes = [("agent", ANTIGRAVITY), ("mixed", ANTIGRAVITY), ("agent", "other-agent"), ("human", None),
                    ("too_little_data", None)]
        rows = [row(i, "agy", "agent", "act", verdict, name) for i, (verdict, name) in enumerate(outcomes)]
        cells = recorded_cohorts.build(rows, {}, COHORTS, LIMIT_S)
        self.assertEqual(cells, [{"label": "agy", "mode": "act", "truth": "agent", "sessions": 5,
                                  "classes": {"agent": 2, "mixed": 1, "human": 1, "too_little_data": 1},
                                  "expected_name": ANTIGRAVITY, "named_agent_or_mixed": 2}])
        self.assertIn("| agy | act | agent | 5 | 2 | 1 | 1 | 2/5 (`antigravity-browser`) | — |",
                      recorded_cohorts.markdown(cells, LIMIT_S))

    def test_each_task_has_its_own_line_and_a_clean_recording_has_none(self):
        rows = [row(1, "agy", "agent", "act", "agent", ANTIGRAVITY),
                row(2, "agy", "agent", "read", "too_little_data"),
                row(3, "agy-human", "human", None, "human")]
        lines = recorded_cohorts.markdown(recorded_cohorts.build(rows, {}, COHORTS, LIMIT_S), LIMIT_S)
        self.assertIn("| agy | act | agent | 1 | 1 | 0 | 0 | 1/1 (`antigravity-browser`) | — |", lines)
        self.assertIn("| agy | read | agent | 1 | 0 | 0 | 1 | 0/1 (`antigravity-browser`) | — |", lines)
        self.assertIn("| agy-human | — | human | 1 | 0 | 0 | 0 | — | — |", lines)

    def test_other_labels_and_answers_the_cohort_does_not_count_are_left_out(self):
        rows = [row(1, "codex", "agent", "act", "agent"), row(2, "agy", "human", None, "human"),
                row(3, "agy-human", "agent", "act", "agent")]
        self.assertEqual(recorded_cohorts.build(rows, {}, COHORTS, LIMIT_S), [])
        self.assertEqual(recorded_cohorts.markdown([], LIMIT_S), [])

    def test_hand_offs_count_the_misses_also_in_sessions_without_a_timeline(self):
        rows = [row(i, "agy", "mixed", "act", verdict)
                for i, verdict in enumerate(("mixed", "mixed", "agent", "too_little_data"))]
        handoffs = {0: {"true_handoffs": 1, "verdict": {"handoff_errors_s": [2.0]}},
                    1: {"true_handoffs": 1, "verdict": {"handoff_errors_s": [5.0]}},
                    2: {"true_handoffs": 1, "verdict": {"handoff_errors_s": [None]}},
                    3: {"true_handoffs": 1, "verdict": None},
                    "other": {"true_handoffs": 1, "verdict": {"handoff_errors_s": [0.0]}}}
        cell, = recorded_cohorts.build(rows, handoffs, COHORTS, LIMIT_S)
        self.assertEqual(cell["handoffs"], {"true": 4, "found": 2, "within_limit": 1})
        self.assertIn("| agy | act | mixed | 4 | 1 | 2 | 1 | — | 2/4 (1) |", recorded_cohorts.markdown([cell], LIMIT_S))


if __name__ == "__main__":
    unittest.main()
