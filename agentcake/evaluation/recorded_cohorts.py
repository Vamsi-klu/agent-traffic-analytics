"""The cohort table: chosen labels counted on their own (data/eval.json "recorded.mode_cohorts"), per task and answer:
the recorder's recordings by their label and a CAKE_HOME's labelled sessions by their line's group. It only reports:
every session stays in every pool.

    build(rows, handoffs, cohorts, limit_s) -> [cell]   rows: the clean and the labelled recordings' session rows and
                                                        the CAKE_HOME's
    markdown(cells, limit_s) -> [line]                  the report's section, none when there is no cell

A cell: {"label", "mode" (the task its truth line names: act or read, None for a clean recording or a CAKE_HOME
session), "truth", "sessions", "classes" (how many sessions got each class), "expected_name" and
"named_agent_or_mixed" (judged agent or mixed with the list name the cohort expects) when the cohort names one,
"handoffs" ({"true", "within_limit", "a5_samples", "a5_median_s"}) for its hand-offs}.
"""
from agentcake.evaluation import takeovers
from agentcake.evaluation.sessions import TOO_LITTLE
from agentcake.evaluation.stats import tally

AGENTLIKE = ("agent", "mixed")
DASH = "—"


def build(rows, handoffs, cohorts, limit_s):
    """Every session of a cohort's label whose answer the cohort counts, those with too little data included."""
    groups = {}
    for row in rows:
        cohort = cohorts.get(row["group"])
        truth = row["truth"]
        if cohort is not None and truth.get("class") in cohort["truth"]:
            groups.setdefault((row["group"], truth.get("mode"), truth["class"]), []).append(row)
    cells = []
    for (label, mode, truth), members in groups.items():
        cell = {"label": label, "mode": mode, "truth": truth, "sessions": len(members),
                "classes": tally(row["class"] for row in members)}
        name = cohorts[label].get("name")
        if name and truth == "agent":
            cell["expected_name"] = name
            cell["named_agent_or_mixed"] = sum(row["class"] in AGENTLIKE and row["name"] == name for row in members)
        if truth == "mixed":
            cell["handoffs"] = _handoffs([handoffs[row["id"]] for row in members if row["id"] in handoffs], limit_s)
        cells.append(cell)
    return sorted(cells, key=lambda c: (c["label"], c["mode"] or "", c["truth"]))


def _handoffs(rows, limit_s):
    """Every true hand-off counts, also in a session with no timeline; one is within the limit when the timeline marked
    one in the same direction that close. A5's median is over the sessions judged Human + agent, a miss counted as over
    the limit (takeovers.summary)."""
    errors = [error for row in rows if row["verdict"] for error in row["verdict"]["handoff_errors_s"]]
    a5 = takeovers.summary(rows, "verdict", limit_s)["in_mixed"]
    return {"true": sum(row["true_handoffs"] for row in rows),
            "within_limit": sum(error is not None and error <= limit_s for error in errors),
            "a5_samples": a5["handoffs_true"], "a5_median_s": a5["handoff_error_median_s"]}


def markdown(cells, limit_s):
    """The section: one line per label, task and answer."""
    if not cells:
        return []
    lines = ["## Recording cohorts", "",
             "| label | task | answer | sessions | Agent | Mixed | Too little data | Agent or Mixed with the expected "
             f"name | hand-offs within {limit_s} s / true | A5 median (hand-offs) |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for cell in cells:
        n, classes = cell["sessions"], cell["classes"]
        name, handoffs = cell.get("expected_name"), cell.get("handoffs")
        named = f"{cell['named_agent_or_mixed']}/{n} (`{name}`)" if name else DASH
        timed = f"{handoffs['within_limit']}/{handoffs['true']}" if handoffs and handoffs["true"] else DASH
        lines.append(f"| {cell['label']} | {cell['mode'] or DASH} | {cell['truth']} | {n} | {classes.get('agent', 0)} | "
                     f"{classes.get('mixed', 0)} | {classes.get(TOO_LITTLE, 0)} | {named} | {timed} | "
                     f"{_a5(handoffs)} |")
    return lines + [""]


def _a5(handoffs):
    if not handoffs or not handoffs["a5_samples"]:
        return DASH
    median = handoffs["a5_median_s"]
    shown = "over the limit" if median is None else f"{median:.3g} s"
    return f"{shown} ({handoffs['a5_samples']})"
