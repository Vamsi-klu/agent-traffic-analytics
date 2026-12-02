"""agentcake/detect/approach_speed.py: how fast the pointer covers a long way to what it presses, and the model's
session-level check that reads it (model.py, basis "quick_approaches").

    python3 -I -m unittest discover -s tests -v      (from the repository root)

Made-up paths, nobody recorded them: a program's cursor sweeps across the page in a sixth of a second and presses at
once; a hand takes most of a second over the same way and pauses on the target before it presses. A session is
evidence from min_quick long approaches on; the check holds when min_quick of them are quick and they are at least the
share. It is one kind of evidence (how the pointer approaches each click): alone the model is unsure, with a second
kind it names an agent, and never without a mouse.
"""
import math
import os
import sys
import types
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from agentcake.detect import approach_speed, arrival, model  # noqa: E402
from test_arrival import homing  # noqa: E402
from test_cadence import script, typed  # noqa: E402
from test_model import ev  # noqa: E402

PARAMS = model.load_params()["approach_speed"]
TARGET = (1150, 428)  # inside the field r=[1000, 400, 200, 40], off its centre
STARTS = ((150, 900), (1800, 80), (200, 150), (1750, 950))  # each more than 900 px from the target
BOX = [1000, 400, 200, 40]
EVERY_MS = 16  # a move every 16 ms, as a 60 Hz pointer sends them


def ease_out(u):
    return 1 - (1 - u) ** 3  # a program's tween: fastest at the start


def approach(t0, start, travel_ms, dwell_ms, pace, pointer="mouse", every_ms=EVERY_MS, drift=()):
    """A path from start to TARGET in travel_ms at the given pace (a move every every_ms), a press dwell_ms after the
    last move, and its click. drift: small moves near the start before the travel begins, (ms before t0, dx, dy)."""
    out = [ev(t0 - before, "mousemove", cx=start[0] + dx, cy=start[1] + dy) for before, dx, dy in drift]
    steps = max(1, round(travel_ms / every_ms))
    for k in range(steps + 1):
        f = pace(k / steps)
        out.append(ev(t0 + k * travel_ms / steps, "mousemove", cx=round(start[0] + (TARGET[0] - start[0]) * f),
                      cy=round(start[1] + (TARGET[1] - start[1]) * f)))
    press = t0 + travel_ms + dwell_ms
    return out + [ev(press, "mousedown", cx=TARGET[0], cy=TARGET[1]),
                  ev(press + 40, "mouseup", cx=TARGET[0], cy=TARGET[1]),
                  ev(press + 41, "click", cx=TARGET[0], cy=TARGET[1], d=1, pt=pointer, r=BOX)]


def sweep(t0, start, **kwargs):
    """A program's cursor: the whole way in 150 ms, the press 5 ms after it arrives."""
    return approach(t0, start, 150, 5, ease_out, **kwargs)


def hand(t0, start, **kwargs):
    """A hand: the same way in 800 ms, most of it in a quick stroke and the rest homing in slowly (test_arrival's
    pace), then 200 ms on the target before the press (the site owner's own long approaches on the test shop took
    about a second, median)."""
    return approach(t0, start, 800, 200, homing, **kwargs)


def session(makers, t0=1000, gap_ms=5000, **kwargs):
    """One approach and click per maker, gap_ms apart, from changing places."""
    out = []
    for n, make in enumerate(makers):
        out += make(t0 + n * gap_ms, STARTS[n % len(STARTS)], **kwargs)
    return out


def distance(start):
    return math.dist(start, TARGET)


class Approaches(unittest.TestCase):
    def test_a_sweep_across_the_page_is_quick(self):
        [(start, press, px, ms)] = approach_speed.approaches(sweep(1000, STARTS[0]), PARAMS)
        self.assertEqual((start, press), (1000, 1155))
        self.assertAlmostEqual(px, distance(STARTS[0]), delta=1)
        self.assertGreater(px / ms, PARAMS["quick_px_per_ms"])

    def test_a_hand_takes_its_time_over_the_same_way(self):
        [(_, _, px, ms)] = approach_speed.approaches(hand(1000, STARTS[0]), PARAMS)
        self.assertLess(px / ms, PARAMS["quick_px_per_ms"] / 2)

    def test_the_drift_of_a_resting_pointer_is_not_travel(self):
        """Two small moves near the start, the last 150 ms before the sweep (closer than join_ms): the approach
        starts where the travel does."""
        events = sweep(1000, STARTS[0], drift=((300, 3, -2), (150, 6, 1)))
        [(start, _, _, _)] = approach_speed.approaches(events, PARAMS)
        self.assertEqual(start, 1000)

    def test_a_short_way_is_not_a_long_approach(self):
        near = (TARGET[0] - 150, TARGET[1] + 150)
        self.assertEqual(approach_speed.approaches(sweep(1000, near), PARAMS), [])

    def test_a_second_press_without_a_new_move_adds_nothing(self):
        events = sweep(1000, STARTS[0])
        events += [ev(1400, "mousedown", cx=TARGET[0], cy=TARGET[1]), ev(1440, "mouseup", cx=TARGET[0], cy=TARGET[1])]
        self.assertEqual(len(approach_speed.approaches(events, PARAMS)), 1)

    def test_replay_sampling_keeps_the_measure(self):
        """A recording that keeps a move at most every 50 ms (rrweb's sampling) measures the same sweep as quick."""
        [(_, _, px, ms)] = approach_speed.approaches(sweep(1000, STARTS[0], every_ms=50), PARAMS)
        self.assertGreater(px / ms, PARAMS["quick_px_per_ms"])

    def test_a_replay_that_misses_the_way_back_from_an_overshoot_is_not_quicker(self):
        """The pointer overshoots to x 1600 and comes back to press at x 1400: a replay's move every 50 ms misses the
        way back, but the press keeps its place, so the replay measures the approach no quicker than the raw input."""
        press = ev(1125, "mousedown", cx=1400, cy=500)
        raw = [ev(1000 + t, "mousemove", cx=1000 + 6 * t, cy=500) for t in range(0, 101, 4)]
        raw += [ev(1110, "mousemove", cx=1500, cy=500), ev(1120, "mousemove", cx=1400, cy=500), press]
        replay = [ev(1000 + t, "mousemove", cx=1000 + 6 * t, cy=500) for t in (0, 50, 100)] + [press]
        [(_, _, raw_px, raw_ms)] = approach_speed.approaches(raw, PARAMS)
        [(_, _, replay_px, replay_ms)] = approach_speed.approaches(replay, PARAMS)
        self.assertLessEqual(replay_px / replay_ms, raw_px / raw_ms)

    def test_a_place_that_is_no_number_is_no_place(self):
        """A record that names its place with something else than a number (anything may post to collect): a move
        like that is left out, and a press like that ends its approach at the path's last move."""
        events = sweep(1000, STARTS[0])
        for e in events:
            if e["ty"] == "mousedown":
                e["cx"] = str(e["cx"])
        events.insert(3, ev(1040, "mousemove", cx="far", cy=None))
        events.insert(4, ev(1041, "mousemove", cx=10 ** 400, cy=0))  # a JSON number no float holds
        [(_, _, px, _)] = approach_speed.approaches(events, PARAMS)
        self.assertAlmostEqual(px, distance(STARTS[0]), delta=1)

    def test_aimed_paths_come_one_at_a_time(self):
        """A path holds every move back to the burst's first: kept all at once, a long burst with many presses holds
        a copy for each press."""
        self.assertIsInstance(arrival.aimed_paths(sweep(1000, STARTS[0]), PARAMS), types.GeneratorType)

    def test_one_long_way_counts_once_however_many_presses_follow_it(self):
        """Two more presses right after a sweep's, a pixel's move before each: their moves join the sweep's (under
        join_ms apart), but the way before the first press is not counted again for the others."""
        events = sweep(1000, STARTS[0])
        for t in (1220, 1300):
            events += [ev(t, "mousemove", cx=TARGET[0] + 1, cy=TARGET[1]), ev(t + 10, "mousedown", cx=TARGET[0] + 1,
                                                                             cy=TARGET[1])]
        self.assertEqual(len(approach_speed.approaches(events, PARAMS)), 1)


class Judge(unittest.TestCase):
    def test_enough_quick_approaches_hold(self):
        found = approach_speed.judge(session([sweep] * PARAMS["min_quick"]), PARAMS)
        self.assertEqual((found["holds"], found["quick"], found["approaches"]),
                         (True, PARAMS["min_quick"], PARAMS["min_quick"]))
        last = 1000 + (PARAMS["min_quick"] - 1) * 5000
        self.assertEqual(found["span"], [1000, last + 155 + 41], "first quick move to the last quick click")

    def test_the_stretch_ends_at_the_last_quick_press_when_it_made_no_click(self):
        """The last quick press starts a drag and makes no click; the next click comes from a press half a minute
        later, which is no part of the stretch."""
        last_press = 1000 + (PARAMS["min_quick"] - 1) * 5000 + 155
        events = [e for e in session([sweep] * PARAMS["min_quick"]) if not (e["ty"] == "click" and e["t"] > last_press)]
        later = last_press + 30_000
        events += [ev(later, "mousedown", cx=TARGET[0], cy=TARGET[1]), ev(later + 41, "click", cx=TARGET[0],
                                                                         cy=TARGET[1], d=1, pt="mouse", r=BOX)]
        self.assertEqual(approach_speed.judge(events, PARAMS)["span"], [1000, last_press])

    def test_a_keyboard_click_after_the_last_quick_press_is_no_part_of_the_stretch(self):
        """The last quick press makes no click; half a minute later Enter activates a button (a click with detail 0
        and no press of its own): the stretch ends at the press."""
        last_press = 1000 + (PARAMS["min_quick"] - 1) * 5000 + 155
        events = [e for e in session([sweep] * PARAMS["min_quick"]) if not (e["ty"] == "click" and e["t"] > last_press)]
        events.append(ev(last_press + 30_000, "click", cx=TARGET[0], cy=TARGET[1], d=0, r=BOX))
        self.assertEqual(approach_speed.judge(events, PARAMS)["span"], [1000, last_press])

    def test_fewer_long_approaches_than_min_quick_are_no_evidence(self):
        self.assertIsNone(approach_speed.judge(session([sweep] * (PARAMS["min_quick"] - 1)), PARAMS))

    def test_quick_approaches_under_the_share_do_not_hold(self):
        makers = [sweep] * PARAMS["min_quick"] + [hand] * (PARAMS["min_quick"] + 1)
        found = approach_speed.judge(session(makers), PARAMS)
        self.assertLess(found["share"], PARAMS["quick_share_at_least"])
        self.assertFalse(found["holds"])

    def test_a_hand_never_holds(self):
        found = approach_speed.judge(session([hand] * 12), PARAMS)
        self.assertEqual((found["quick"], found["holds"]), (0, False))


class SessionCheck(unittest.TestCase):
    """The model's basis quick_approaches."""

    def test_alone_it_is_one_kind_of_evidence_and_not_enough(self):
        result = model.judge_session(session([sweep] * PARAMS["min_quick"]))
        self.assertTrue(result["evidence"]["quick_approaches"]["holds"])
        self.assertEqual((result["verdict"], result["evidence"]["one_kind"]), ("unsure", "approach"))

    def test_with_a_second_kind_it_makes_an_agent(self):
        events = session([sweep] * PARAMS["min_quick"]) + typed(script(t0=60_000))
        result = model.judge_session(events)
        self.assertEqual(result["verdict"], "agent")
        self.assertIn("quick_approaches", result["basis"])
        [check] = [c for c in result["timeline"]["checks"] if c["check"] == "quick_approaches"]
        last = 1000 + (PARAMS["min_quick"] - 1) * 5000
        self.assertEqual((check["from"], check["to"]), (1000, last + 155 + 41))
        clicks = [a for a in result["timeline"]["actions"] if a["t"] < 60_000]
        self.assertEqual({a["who"] for a in clicks}, {"agent"}, "every click in the stretch is the agent's")

    def test_never_without_a_mouse(self):
        """A pen's hover moves and presses: the same paths, but no mouse drives the pointer."""
        events = session([sweep] * PARAMS["min_quick"], pointer="pen") + typed(script(t0=60_000))
        result = model.judge_session(events + [ev(500, "pointerdown", cx=10, cy=10, pt="pen")])
        self.assertTrue(result["evidence"]["quick_approaches"]["holds"])
        self.assertNotIn("quick_approaches", result["basis"])

    def test_a_hands_session_is_a_humans(self):
        result = model.judge_session(session([hand] * 12))
        self.assertEqual((result["verdict"], result["evidence"]["quick_approaches"]["holds"]), ("human", False))


if __name__ == "__main__":
    unittest.main()
