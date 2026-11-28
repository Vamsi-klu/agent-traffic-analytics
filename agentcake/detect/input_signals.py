"""Signals for the environment rules read from one page's raw input records: what the page's input events say about
where they came from. Split from env_signals.py, which builds the rest of a page's signals and calls these.

    hidden_input(items, watch) -> {"trusted_hidden", "trusted_pointerdown", "trusted_focused"}
    pointer_input(items, watch) -> {"presses", "presses_above_zero", "presses_after_move", "press_places",
                                    "move_places", "fractional_move_places", "dpr_min"}

items: the page's raw records (cake.js's `r` records, the lab's raw.js items), its geometry records among them; watch:
the rule table's settings for each (env_rules.json signals.hidden_input, signals.pointer_input).

hidden_input is botscent's hidden-document check. pointer_input reads a mouse's trusted pointer events (env_rules.json
family injected_pointer). Chrome gives a mouse or trackpad press a pressure of 0.5 and, on a screen with a pixel ratio
of 2 or more, positions between whole CSS pixels; input a program sends through the DevTools protocol presses with 0
unless it sets a pressure, usually at whole pixels, and moves the pointer to the spot first. Chrome's accessibility
clicks (a screen reader's) also press with 0 at the rounded centre of the element, but move nothing, so:
  presses                 presses that reported a pressure between 0 and 1 (anything else is not read), with or
                          without a position
  presses_above_zero      of those, the ones above 0
  presses_after_move      of those, the ones where the page's last trusted mouse pointermove before the press was at
                          the press's own position: the pointer was moved there first
  press_places            distinct positions of those presses (two presses of one control in one place are one)
  move_places             distinct positions of the trusted mouse pointermoves made after the page's first geometry
                          record with a pixel ratio, so under a pixel ratio the page reported
  fractional_move_places  of those, the ones with a coordinate between two whole CSS pixels
  dpr_min                 the smallest device pixel ratio of the page's own geometry records (they follow the window
                          from one screen to another), left out without one, so the rules read it as unknown; a page
                          that a new session continues has none of its own until its geometry changes
"""
import math

GEO_ITEM = "geo"
GEO_LAYOUT = ("iw", "ih", "ow", "oh", "sx", "sy", "dpr", "sw", "sh")  # raw.js's geo item `g`, in this order


def hidden_input(items, watch):
    """botscent's hidden-document checks over raw input records: trusted input while the document was hidden, the
    pointer presses among it, and the part that arrived while the hidden document still reported focus."""
    hidden = [it for it in items if it.get("ty") in watch["events"] and it.get("tr") == 1 and it.get("vs") == 0]
    return {"trusted_hidden": len(hidden),
            "trusted_pointerdown": sum(1 for it in hidden if it.get("ty") == watch["pointer"]),
            "trusted_focused": sum(1 for it in hidden if it.get("hf") == 1)}


def pointer_input(items, watch):
    """A mouse's trusted pointer events on one page (see the module docstring)."""
    def read(it):  # the geometry records, and a mouse's trusted pointer events
        return it.get("ty") == GEO_ITEM or (it.get("ty") in watch["events"] and it.get("tr") == 1
                                            and it.get("pt") == watch["pointer_type"])

    ordered = sorted(filter(read, items), key=lambda it: it.get("t") if _number(it.get("t")) else 0)
    presses, places, after_move, last_move, moves, ratios = [], set(), 0, None, set(), []
    for it in ordered:
        if it["ty"] == GEO_ITEM:
            ratio = dict(zip(GEO_LAYOUT, it["g"])).get("dpr") if isinstance(it.get("g"), list) else None
            if _ratio(ratio):
                ratios.append(ratio)
            continue
        place = (it["cx"], it["cy"]) if _number(it.get("cx")) and _number(it.get("cy")) else None
        if it["ty"] == watch["move"] and place:
            last_move = place
            if ratios:
                moves.add(place)
        elif it["ty"] == watch["press"] and _number(it.get("pr")) and 0 <= it["pr"] <= 1:
            presses.append(it["pr"])
            if place:
                places.add(place)
                after_move += place == last_move
    out = {"presses": len(presses), "presses_above_zero": sum(1 for pressure in presses if pressure > 0),
           "presses_after_move": after_move, "press_places": len(places), "move_places": len(moves),
           "fractional_move_places": sum(1 for x, y in moves if not (_whole(x) and _whole(y)))}
    if ratios:
        out["dpr_min"] = min(ratios)
    return out


def _ratio(value):
    """A device pixel ratio: a positive finite number (an integer is never converted, however large)."""
    return _number(value) and (isinstance(value, int) or math.isfinite(value)) and value > 0


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _whole(value):
    """A whole number of pixels, without converting an integer to float (a huge one would not fit)."""
    return isinstance(value, int) or value.is_integer()
