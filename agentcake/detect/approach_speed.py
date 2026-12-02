"""How fast the pointer covers a long way to what it presses: a hand takes its time over a long way and homes in on
the target (Fitts' law), a cursor a program moves sweeps across the page and presses as it arrives. The model's
session-level check quick_approaches (model.py) reads it, with a mouse only.

    judge(events, params) -> {"approaches", "quick", "share", "holds", "span"} or None
    approaches(events, params) -> [(start_ms, press_ms, distance_px, duration_ms)] for each long aimed movement

An aimed movement is the pointer's path before a mouse button goes down, as arrival.aimed_paths() finds one: its moves
back to the first pause of join_ms or more, the last move at most press_within_ms before the press; a press with no
new move since the last one adds nothing. Only its moves after the previous press count, so the way to one press is
never counted again for the next. Its travel starts at the last move within head_px of where the path began (a
resting hand's drift is no travel). It is a long approach from min_px between that start and where the press was made
(the path's last move when the press record has no place), and its speed is that distance over the time from the
start to the press, so a pause on the target before pressing slows it too. A rrweb recording keeps fewer moves (the
first of a burst and one every 50 ms after it) and each press with its time and place, so a way back from an overshoot
that it missed does not lengthen an approach.
A session's long approaches are evidence from min_quick on; the check holds when at least min_quick of them come
at quick_px_per_ms or faster and they are at least quick_share_at_least of all (None, no evidence, with fewer long
approaches: a short visit says nothing). The stretch it covers runs from the first quick approach's start to the
click of the last one's press (arrival.click_after(): a mouse's click before the next press, else the press's own
time, as for a drag).
Measured on 2026-11-30: of 5,245 people in the public human data sets, the highest share of long approaches at
2 px/ms or faster in a session with two of them was 0.27, at 3 px/ms 0.10; the site owner's 10 recordings on a test
shop peaked at 2.4 px/ms. Instinct's cloud computer made all six of its long approaches at 3.4 to 7.3 px/ms (its raw
input, as this module measures it). Measured again on 2026-12-01, with each approach starting after the previous
press and ending where its press was made: of 8,623 sessions of people in the evaluation's human data sets, none
holds the check, nor at the next looser value of each number.
"""
import bisect
import math

from agentcake.detect import arrival, rrweb_events


def approaches(events, params):
    """(travel start, press, distance, duration) of each long aimed movement, in time order."""
    presses = sorted(e["t"] for e in events if e.get("ty") == "mousedown")
    places = {e["t"]: arrival.place(e) for e in events if e.get("ty") == "mousedown"}
    out = []
    for press, path in arrival.aimed_paths(events, params):
        before = bisect.bisect_left(presses, press)
        if before:  # the way to the previous press is that press's approach: a path that also holds it starts after it
            path = [move for move in path if move[0] > presses[before - 1]] or path[-1:]
        travel = _travel_start(path, params["head_px"])
        distance = math.dist(travel[1:], _place(places.get(press), path[-1]))
        if distance >= params["min_px"] and press > travel[0]:
            out.append((travel[0], press, distance, press - travel[0]))
    return out


def judge(events, params):
    """The session's long approaches (see the module docstring): how many, how many are quick, their share, whether
    the check holds, and the stretch [from, to] it covers; None with fewer than min_quick."""
    found = approaches(events, params)
    if len(found) < params["min_quick"]:
        return None
    quick = [(start, press) for start, press, distance, ms in found if distance / ms >= params["quick_px_per_ms"]]
    share = len(quick) / len(found)
    holds = len(quick) >= params["min_quick"] and share >= params["quick_share_at_least"]
    presses = sorted(e["t"] for e in events if e.get("ty") == "mousedown")
    clicked = arrival.mouse_click_times(events)
    span = [quick[0][0], arrival.click_after(quick[-1][1], presses, clicked)] if quick else None
    return {"approaches": len(found), "quick": len(quick), "share": share, "holds": holds, "span": span}


def _travel_start(path, head_px):
    """The last move of the path still within head_px of its first one."""
    first = path[0]
    return [move for move in path if math.dist(move[1:], first[1:]) <= head_px][-1]


def _place(pressed, last_move):
    """Where the press was made, as (x, y): its own record's place (arrival.place()), else the path's last move (a
    replay's press without a place keeps rrweb_events.NO_COORDINATE)."""
    if pressed is not None and rrweb_events.NO_COORDINATE not in pressed:
        return pressed
    return last_move[1:]
