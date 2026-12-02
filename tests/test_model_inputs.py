"""The behaviour model on ordinary input of a person's that it read as an agent's (agentcake/detect/model.py,
features.py, pointer_features.py), from the Codex review of the behaviour layer.

    python3 -I -m unittest discover -s tests -p test_model_inputs.py -v      (from the AgentCake folder)

- Moves stamped the same millisecond are a burst of movement (a browser that rounds event times, as Firefox's
  resistFingerprinting does, stamps many alike): the move rate counts them as one, not as a pointer that never moved
  in a burst (a rate of 0, the model's evidence of a scripted pointer).
- The moves WebKit reports where a resting pointer already was, just after a wheel or a scroll (pointer_features.py's
  hover updates), are no movement for the move rate either.
- A held key's repeats (cake.js's rp) are not presses: their even pace is the keyboard's, not a typing rhythm.
- A click made with the keyboard reports 0 for every position, so it is no place where the screen and page positions
  agree.
- The clicks, inputs and changes a page's own scripts dispatch (a carousel's element.click()) are not the visitor's
  actions, so they do not bring a session up to the actions the model needs (a script's device events still do: they
  are the untrusted rule's).
- A move without a place (an rrweb position without x and y, a raw move whose place was not a number) is at no place,
  not at (0, 0); a box too small to halve has no centre, and places too far apart for a float are no places.
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from agentcake.detect import behavior, features, model, pointer_features, rrweb_events, segment, timeline  # noqa: E402
from test_model import ev  # noqa: E402

PARAMS = segment.load_params()["features"]
T0 = 1_794_500_000_000


def wheel_scrolls(*times):
    return [e for t in times for e in (ev(t, "wheel"), ev(t + 10, "scroll"))]


class MoveRate(unittest.TestCase):
    def test_moves_stamped_alike_are_a_burst(self):
        moves = [ev(t, "mousemove", cx=x, cy=0) for t, x in ((0, 0), (0, 5), (500, 10), (500, 15), (1000, 20))]
        self.assertEqual(model.active_move_rate(moves), 5 / 0.05)  # the burst time's floor, min_active_s

    def test_webkits_hover_updates_after_a_scroll_are_no_movement(self):
        rest = {"cx": 300, "cy": 200, "mx": 0, "my": 0}
        events = [ev(0, "mousemove", cx=300, cy=200, mx=4, my=1), ev(1000, "wheel"), ev(1010, "scroll"),
                  ev(1100, "mousemove", **rest), ev(3000, "wheel"), ev(3010, "scroll"), ev(3100, "mousemove", **rest)]
        self.assertIsNone(model.active_move_rate(events), "one move of the pointer's own: no rate")


class HeldKeys(unittest.TestCase):
    def test_a_held_keys_repeats_are_no_typing_rhythm(self):
        held = [ev(0, "keydown", kc="delete")] + [ev(500 + 33 * k, "keydown", kc="delete", rp=1) for k in range(12)]
        values = features.segment_features(held)
        self.assertEqual(values["keys_n"], 1)
        self.assertIsNone(values["key_iv_cv"])
        self.assertIsNone(values["key_burst"])


class KeyboardClicks(unittest.TestCase):
    def test_a_keyboard_click_is_no_place_where_screen_and_page_agree(self):
        """A full-screen window (screen and page positions alike) where one mouse click and one Enter were made."""
        clicks = [ev(1000, "click", cx=200, cy=100, sx=200, sy=100, d=1, pt="mouse"),
                  ev(3000, "click", cx=0, cy=0, sx=0, sy=0, d=0)]
        index = pointer_features.PointerIndex(clicks, PARAMS)
        self.assertEqual(index.screen_equal_places, 1)
        self.assertIsNone(pointer_features.measure(clicks[1:], index, PARAMS)["screen_eq_client"])


class PagesOwnScripts(unittest.TestCase):
    def test_a_carousels_clicks_bring_no_session_up_to_the_actions_needed(self):
        clicks = [ev(1000, "mousedown", cx=400, cy=300, d=1, pt="mouse"),
                  ev(1000, "click", cx=400, cy=300, d=1, pt="mouse", r=[350, 280, 100, 40])]
        carousel = [ev(t, "click", cx=0, cy=0, d=0, tr=0) for t in (6000, 12000)]
        for result in (behavior.run(raw=clicks + carousel), model.judge_session(clicks + carousel)):
            self.assertEqual((result["verdict"], result["evidence"]["reason"], result["n_actions"]),
                             ("too_little_data", "few_actions", 1))

    def test_a_scripts_device_events_still_count(self):
        downs = [ev(t, "mousedown", cx=100 * k, cy=300, d=1, tr=0) for k, t in enumerate((1000, 6000, 12000))]
        self.assertNotEqual(behavior.run(raw=downs + wheel_scrolls(15000, 21000))["verdict"], "too_little_data")


class NoPlace(unittest.TestCase):
    def test_an_rrweb_position_without_x_and_y_is_no_move(self):
        moves = [{"type": 3, "timestamp": T0 + t, "data": {"source": 1, "positions": [{"id": 1, "timeOffset": 0}]}}
                 for t in (0, 500)]
        self.assertEqual([e for e in rrweb_events.events_from_rrweb(moves) if e["ty"] == "mousemove"], [])

    def test_a_raw_move_without_a_place_is_no_move_on_the_timeline(self):
        click = ev(1000, "click", cx=400, cy=300, d=1, pt="mouse")
        self.assertEqual(timeline.actions([ev(995, "mousemove"), click], session_start=0)[0]["features"],
                         timeline.actions([click], session_start=0)[0]["features"])

    def test_a_box_too_small_to_halve_has_no_centre(self):
        click = ev(1000, "click", cx=0, cy=0, d=1, pt="mouse", r=[0, 0, 5e-324, 10])
        self.assertIsNone(features.segment_features([click], [click])["click_center_norm"])



class SecondRound(unittest.TestCase):
    """From the review's second round: a moment's events in the order they came, the moves a hand makes, numbers a
    float holds, each press's own page, a page's own scripted clicks and rrweb codes that are numbers."""

    def test_a_move_that_came_after_a_click_in_its_millisecond_is_no_approach_to_it(self):
        events = [ev(50, "mousemove", cx=0, cy=0), ev(80, "mousemove", cx=5, cy=0),
                  ev(100, "click", cx=5, cy=0, d=1, pt="mouse"), ev(100, "mousemove", cx=205, cy=0)]
        self.assertEqual(model.teleport_clicks(events), [])

    def test_moves_stamped_the_clicks_millisecond_before_it_count(self):
        moves = [ev(1000, "mousemove", cx=10 * k, cy=0) for k in range(10)]
        click = ev(1000, "click", cx=90, cy=0, d=1, pt="mouse")
        self.assertEqual(features.segment_features(moves + [click])["moves_before_click"], 10)

    def test_a_resting_pointers_update_after_a_wheel_keeps_the_assistive_signs(self):
        keys = [ev(1000 + 400 * k, "keydown", kc="tab") for k in range(12)]
        wheel = [ev(9500, "wheel", cx=300, cy=200), ev(9510, "scroll"),
                 ev(9600, "mousemove", cx=300, cy=200, mx=0, my=0)]
        self.assertIsNotNone(behavior.assistive_signs(keys + wheel))

    def test_moves_without_a_place_give_no_move_rate(self):
        self.assertIsNone(model.active_move_rate([ev(0, "mousemove"), ev(500, "mousemove")]))

    def test_a_speed_no_float_holds_is_not_measured(self):
        moves = [ev(t, "mousemove", cx=k, cy=0) for k, t in enumerate((0.0, 5e-324, 1e-323))]
        self.assertIsNone(features.segment_features(moves)["speed_cv"])

    def test_a_press_is_compared_with_its_own_pages_pointer_events(self):
        page_a = [ev(1000 + 20 * k, "mousemove", cx=10 * k, cy=10, sx=10 * k + 50, sy=90, pg="a") for k in range(6)]
        press = [ev(1200, t, cx=60, cy=10, sx=60 + 400, sy=10 + 300, d=1, pt="mouse", pg="b")
                 for t in ("mousedown", "click")]
        index = pointer_features.PointerIndex(page_a + press, PARAMS)
        self.assertFalse(pointer_features.measure(page_a + press, index, PARAMS)["screen_offset_jump"], "no jump")

    def test_a_pages_scripted_clicks_are_no_part_of_what_the_model_or_the_actions_read(self):
        typing = [ev(1000 + 100 * k, "keydown", kc="letter") for k in range(9)]
        scripted = [ev(1250, "click", cx=0, cy=0, d=0, tr=0), ev(1550, "change", tr=0)]
        self.assertEqual(model.judge_session(typing + scripted + wheel_scrolls(5000, 11000)),
                         model.judge_session(typing + wheel_scrolls(5000, 11000)))
        from agentcake.detect import visitor_actions
        self.assertEqual([e["t"] for e, _ in visitor_actions.found(typing + scripted)], [e["t"] for e in typing])

    def test_true_is_no_rrweb_code(self):
        moves = [{"type": 3, "timestamp": T0 + t, "data": {"source": True, "positions": [{"x": 5, "y": 5}]}}
                 for t in (0, 5000)]
        self.assertEqual([e for e in rrweb_events.events_from_rrweb(moves) if e["ty"] == "mousemove"], [])



class ThirdRound(unittest.TestCase):
    """From the review's third round: dispatch order in three more lookups, a page's scripted events in three more
    readers, and key rhythm on a clock too coarse to measure it."""

    def test_a_click_repeated_in_place_stays_so_when_a_move_away_came_after_it(self):
        first, second = (ev(t, "click", cx=100, cy=100, d=1, pt="mouse") for t in (1000, 1200))
        index = features.SessionIndex([first, second, ev(1200, "mousemove", cx=400, cy=100)], PARAMS)
        self.assertIn(id(second), index.in_place)

    def test_the_jump_into_a_clicks_last_move_is_from_the_move_dispatched_before_it(self):
        moves = [ev(0, "mousemove", cx=0, cy=0)] + [ev(32, "mousemove", cx=x, cy=0) for x in (30, 60, 90, 120)]
        self.assertEqual(model.teleport_clicks(moves + [ev(40, "click", cx=120, cy=0, d=1, pt="mouse")]), [])

    def test_a_move_dispatched_after_a_press_in_its_millisecond_is_no_part_of_its_approach(self):
        from agentcake.detect import arrival
        events = [ev(25 * k, "mousemove", cx=5 * k, cy=0) for k in range(5)]
        events += [ev(125, "mousedown", cx=20, cy=0, d=1), ev(125, "mousemove", cx=100, cy=0)]
        ((_, path),) = arrival.aimed_paths(events, model.load_params()["arrival"])
        self.assertEqual(path[-1][1:], (20, 0))

    def test_a_scripts_moves_keep_the_assistive_signs(self):
        tabs = [ev(1000 + 2000 * k, "keydown", kc="tab") for k in range(5)]
        scripted = [ev(t, "mousemove", cx=10, cy=10, tr=0) for t in (3500, 7500)]
        self.assertIsNotNone(behavior.assistive_signs(tabs + scripted))

    def test_key_rhythm_on_a_clock_too_coarse_to_measure_it_is_not_measured(self):
        coarse = [ev(t, "keydown", kc="letter") for t in (0, 100, 200, 300, 300, 400)]
        values = features.segment_features(coarse)
        self.assertEqual((values["key_iv_cv"], values["key_burst"]), (None, None))
        fine = coarse + [ev(401, "input", it="insertText")]  # an input 1 ms after a key: a clock that measures
        self.assertIsNotNone(features.segment_features(fine)["key_iv_cv"])

    def test_an_rrweb_input_the_user_did_not_trigger_is_a_scripts(self):
        update = {"type": 3, "timestamp": T0, "data": {"source": 5, "text": "abc", "isChecked": False, "id": 7,
                                                        "userTriggered": False}}
        (event,) = [e for e in rrweb_events.events_from_rrweb([update]) if e["ty"] == "input"]
        self.assertEqual(event["tr"], 0)

    def test_a_carousels_clicks_make_no_pause_reason_and_no_activity(self):
        from agentcake import activity
        from agentcake.detect import weak
        carousel = [ev(3000 * k, "click", cx=0, cy=0, d=0, tr=0) for k in range(6)]
        self.assertEqual(weak._steps(carousel, {"still_ms": 1000})["n"], 0)
        self.assertEqual(activity.times(carousel, None, []), [])



class FourthRound(unittest.TestCase):
    """From the review's fourth round."""

    def test_a_double_click_is_its_two_clicks_not_three_actions(self):
        clicks = [ev(1000, "click", cx=400, cy=300, d=1, pt="mouse", r=[350, 280, 100, 40]),
                  ev(1150, "click", cx=400, cy=300, d=2, pt="mouse", r=[350, 280, 100, 40]),
                  ev(1150, "dblclick", cx=400, cy=300, d=2)]
        self.assertEqual(behavior.run(raw=clicks)["verdict"], "too_little_data")

    def test_a_keyboard_click_does_not_move_the_resting_pointer(self):
        events = [ev(0, "mouseover", cx=300, cy=200)] + [ev(1000 + 400 * k, "keydown", kc="tab") for k in range(6)]
        events += [ev(5000, "click", cx=0, cy=0, sx=0, sy=0, d=0), ev(5100, "wheel"), ev(5110, "scroll"),
                   ev(5200, "mousemove", cx=300, cy=200, mx=0, my=0)]
        self.assertIsNotNone(behavior.assistive_signs(events))

    def test_moves_without_a_place_make_no_segment(self):
        events = [ev(1000, "click", cx=400, cy=300, d=1, pt="mouse"), ev(4000, "mousemove"), ev(7000, "mousemove")]
        self.assertEqual(len(segment.actions(events)), 1)

    def test_the_session_checks_read_no_scripted_move(self):
        scripted = [ev(t, "mousemove", cx=10 * k, cy=0, tr=0) for k, t in enumerate((1000, 1200))]
        result = model.judge_session(scripted + wheel_scrolls(1300, 7000, 13000))
        self.assertIsNone(result["evidence"]["active_move_rate"])

    def test_of_moves_stamped_one_millisecond_the_last_is_where_the_pointer_was(self):
        from agentcake.detect import arrival
        path = [(25.0 * k, 25 * k, 0) for k in range(6)] + [(125.0, 100, 0)]
        self.assertEqual(arrival._on_grid(path, 25)[-1], (100.0, 0.0))

    def test_a_path_all_of_one_millisecond_has_no_grid(self):
        """Round 5: collapsing a millisecond's moves to the last left one sample, and the grid read past it."""
        from agentcake.detect import arrival
        self.assertEqual(arrival._on_grid([(100.0, 20 * k, 0) for k in range(5)], 25), [])
        events = [ev(100, "mousemove", cx=20 * k, cy=0) for k in range(5)] + [ev(150, "mousedown", cx=80, cy=0, d=1)]
        self.assertIsNone(arrival.judge(events, model.load_params()["arrival"]))

    def test_a_named_pointer_type_that_is_no_mouse_is_no_mouse(self):
        events = [ev(0, "pointerdown", pt="vendor-stylus"), ev(10, "mousemove", cx=1, cy=1)]
        self.assertFalse(model.mouse_pointer(events))

    def test_an_rrweb_input_a_script_made_is_no_activity(self):
        from agentcake import activity
        update = {"type": 3, "timestamp": T0 + 60000, "data": {"source": 5, "text": "abc", "isChecked": False,
                                                                "id": 7, "userTriggered": False}}
        self.assertEqual(activity.times(None, [update], []), [])

    def test_a_screen_of_one_measured_side_has_no_size(self):
        from agentcake.detect import weak
        self.assertIsNone(weak._size({"w": 1280, "h": None}))

    def test_a_value_nested_beyond_recursion_is_kept_as_none(self):
        from agentcake.detect import verdict_text
        nested = []
        for _ in range(5000):
            nested = [nested]
        self.assertIsNone(verdict_text._copied(nested))


if __name__ == "__main__":
    unittest.main()
