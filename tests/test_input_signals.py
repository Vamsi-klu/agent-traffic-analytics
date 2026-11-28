"""pointer_input, a page's mouse input as its pointer events report it (agentcake/detect/input_signals.py, read by the
environment rules' family injected_pointer), through env_signals.from_lab and from_cake.

    python3 -I -m unittest discover -s tests -p test_input_signals.py -v      (from the repository root)

Made-up records only: a trackpad's fractional positions, a program's zero-pressure presses where it moved first, and
Chrome's accessibility clicks, which press with 0 at the element's rounded centre without moving the pointer.
"""
import os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from agentcake.detect import env_signals  # noqa: E402
from test_env_signals import batch, env_report, raw_report  # noqa: E402


def made_up(kind, **fields):
    """One made-up raw input record of this type (hand-written, no visitor's)."""
    return {"ty": kind, **fields}


class LabFormat(unittest.TestCase):
    def test_pointer_input_counts_a_mouses_presses_and_where_the_pointer_moved(self):
        """Only a mouse's trusted pointer events count. A press counts when it reports a pressure from 0 to 1, and as
        after a move when the last pointermove before it was at its own spot; move places are the distinct positions
        of the pointermoves after the page's first geometry record; the pixel ratio comes from the page's own geometry
        records, not its environment record."""
        events = [
            made_up("pointermove", t=0, tr=1, pt="mouse", cx=50, cy=60),  # before any geometry record: no place
            {"t": 1, "ty": "geo", "g": [1512, 862, 1512, 949, 0, 25, 2, 1512, 982]},
            made_up("pointermove", t=2, tr=1, pt="mouse", cx=100.5, cy=200.25),
            {"t": 3, "ty": "pointerover", "tr": 1, "pt": "mouse", "cx": 100.5, "cy": 200.25},  # not a move
            {"t": 4, "ty": "pointerdown", "tr": 1, "pt": "mouse", "pr": 0.5, "cx": 101, "cy": 201},  # moved elsewhere
            {"t": 5, "ty": "pointerup", "tr": 1, "pt": "mouse", "pr": 0, "cx": 101, "cy": 201},  # released: no press
            made_up("pointermove", t=6, tr=1, pt="mouse", cx=300, cy=40),
            {"t": 7, "ty": "pointerdown", "tr": 1, "pt": "mouse", "pr": 0, "cx": 300, "cy": 40},  # where it moved
            {"t": 8, "ty": "pointerdown", "tr": 1, "pt": "mouse", "cx": 310, "cy": 40},  # no pressure recorded
            {"t": 9, "ty": "pointerdown", "tr": 1, "pt": "mouse", "pr": -1, "cx": 310, "cy": 40},  # not a pressure
            {"t": 10, "ty": "pointerdown", "tr": 1, "pt": "mouse", "pr": 2, "cx": 310, "cy": 40},  # not a pressure
            made_up("pointermove", t=11, tr=1, pt="mouse", cx=10 ** 400, cy=5),  # whole, however large
            {"t": 11.5, "ty": "pointerdown", "tr": 1, "pt": "mouse", "pr": 0.5},  # a press without a position
            {"t": 12, "ty": "pointerdown", "tr": 0, "pt": "mouse", "pr": 0, "cx": 5.5, "cy": 5},  # a script's
            {"t": 13, "ty": "pointerdown", "tr": 1, "pt": "touch", "pr": 1, "cx": 7.5, "cy": 7},  # a finger
            made_up("mousemove", t=14, tr=1, cx=400, cy=400),  # a mouse event, not a pointer event
        ]
        page = env_signals.from_lab([env_report("load", "/", env={"dpr": 3}), raw_report("meta", "/"),
                                     raw_report("raw", "/", events)])["pages"][0]
        self.assertEqual(page["pointer_input"], {"presses": 3, "presses_above_zero": 2, "presses_after_move": 1,
                                                 "press_places": 2, "move_places": 3, "fractional_move_places": 1,
                                                 "dpr_min": 2})

    def test_an_accessibility_click_moves_nothing_so_no_press_comes_after_a_move(self):
        """Chrome's accessibility click (a screen reader's): pointerdown and pointerup at the element's rounded
        centre with a pressure of 0 and no pointermove (Chromium's simulated click), wherever the mouse rests."""
        events = [made_up("pointermove", t=1, tr=1, pt="mouse", cx=640.5, cy=300.25),  # the mouse, at rest
                  {"t": 2, "ty": "pointerdown", "tr": 1, "pt": "mouse", "pr": 0, "cx": 220, "cy": 418},
                  {"t": 3, "ty": "pointerup", "tr": 1, "pt": "mouse", "pr": 0, "cx": 220, "cy": 418},
                  {"t": 4, "ty": "pointerdown", "tr": 1, "pt": "mouse", "pr": 0, "cx": 512, "cy": 96}]
        pointer = env_signals.from_lab([raw_report("meta", "/"), raw_report("raw", "/", events)])["pages"][0]
        self.assertEqual((pointer["pointer_input"]["presses"], pointer["pointer_input"]["presses_after_move"]), (2, 0))

    def test_moves_count_only_once_a_geometry_record_gave_a_pixel_ratio(self):
        events = [{"t": 1, "ty": "geo", "g": []}] + [made_up("pointermove", t=2 + n, tr=1, pt="mouse", cx=10 * n, cy=5)
                                                      for n in range(10)]
        events.append({"t": 20, "ty": "geo", "g": [1512, 862, 1512, 949, 0, 25, 2, 1512, 982]})
        page = env_signals.from_lab([raw_report("meta", "/"), raw_report("raw", "/", events)])["pages"][0]
        self.assertEqual((page["pointer_input"]["move_places"], page["pointer_input"]["dpr_min"]), (0, 2))

    def test_pointer_input_keeps_the_smallest_pixel_ratio_and_none_when_the_page_reported_none(self):
        moved = [{"ty": "geo", "g": [1512, 862, 1512, 949, 0, 25, 2, 1512, 982]},
                 {"ty": "geo", "g": [1920, 1050, 1920, 1080, 1512, 0, 1, 1920, 1080]},  # dragged to another screen
                 {"ty": "geo", "g": [1920, 1050, 1920, 1080, 1512, 0, 10 ** 400, 1920, 1080]}]  # absurd, but whole
        page = env_signals.from_lab([raw_report("meta", "/"), raw_report("raw", "/", moved)])["pages"][0]
        self.assertEqual(page["pointer_input"]["dpr_min"], 1)
        bare = env_signals.from_lab([env_report("load", "/", env={"dpr": 2}), raw_report("meta", "/"),
                                     raw_report("raw", "/", [])])["pages"][0]  # a ratio only in the env snapshot
        self.assertEqual(bare["pointer_input"], {"presses": 0, "presses_above_zero": 0, "presses_after_move": 0,
                                                 "press_places": 0, "move_places": 0, "fractional_move_places": 0})


class CakeFormat(unittest.TestCase):
    def test_pointer_input_reads_cake_js_raw_records_and_their_geometry(self):
        """A page view's own geometry records give the pixel ratio; a page a new session continues has none until its
        geometry changes, and its environment record (made when the page opened) is not read for it."""
        moves = [made_up("pointermove", t=12, tr=1, pt="mouse", cx=640, cy=360),
                 {"t": 13, "ty": "pointerdown", "tr": 1, "pt": "mouse", "pr": 0, "cx": 640, "cy": 360}]
        geo = {"t": 11.5, "ty": "geo", "hf": 1, "vs": 1, "why": "load",
               "g": [1280, 720, 1280, 800, 0, 25, 2, 1512, 982]}
        env = [{"t": 10, "ty": "page", "n": 1}, {"t": 11, "ty": "env", "env": {"dpr": 2}}]
        opened = env_signals.from_cake([batch("pv-p", 0, 10.5, x=env, r=[geo] + moves)])["pages"][0]
        self.assertEqual(opened["pointer_input"], {"presses": 1, "presses_above_zero": 0, "presses_after_move": 1,
                                                   "press_places": 1, "move_places": 1, "fractional_move_places": 0,
                                                   "dpr_min": 2})
        continued = env_signals.from_cake([batch("pv-p", 0, 10.5, x=env, r=moves)])["pages"][0]
        self.assertNotIn("dpr_min", continued["pointer_input"])


if __name__ == "__main__":
    unittest.main()
