"""The cohort table: chosen labels of the recorder's recordings counted on their own (data/eval.json
"recorded.mode_cohorts"), per task and answer. It only reports: every session stays in every pool.

    build(rows, handoffs, cohorts, limit_s) -> [cell]   rows: the clean and the labelled recordings' session rows
    markdown(cells, limit_s) -> [line]                  the report's section, none when there is no cell

A cell: {"label", "mode" (the task its truth line names: act or read, None for a clean recording), "truth", "sessions",
"classes" (how many sessions got each class), "expected_name" and "named_agent_or_mixed" (judged agent or mixed with
the list name the cohort expects) when the cohort names one, "handoffs" ({"true", "found", "within_limit"}) for its
hand-offs}.
"""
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
    """Every true hand-off counts, also in a session with no timeline; one is found when its error is known."""
    errors = [error for row in rows if row["verdict"] for error in row["verdict"]["handoff_errors_s"]]
    found = [error for error in errors if error is not None]
    return {"true": sum(row["true_handoffs"] for row in rows), "found": len(found),
            "within_limit": sum(error <= limit_s for error in found)}


def markdown(cells, limit_s):
    """The section: one line per label, task and answer."""
    if not cells:
        return []
    lines = ["## Recording cohorts", "",
             "| label | task | answer | sessions | Agent | Mixed | Too little data | Agent or Mixed with the expected "
             f"name | hand-offs found / true (within {limit_s} s) |", "|---|---|---|---|---|---|---|---|---|"]
    for cell in cells:
        n, classes = cell["sessions"], cell["classes"]
        name, handoffs = cell.get("expected_name"), cell.get("handoffs")
        named = f"{cell['named_agent_or_mixed']}/{n} (`{name}`)" if name else DASH
        timed = (f"{handoffs['found']}/{handoffs['true']} ({handoffs['within_limit']})"
                 if handoffs and handoffs["true"] else DASH)
        lines.append(f"| {cell['label']} | {cell['mode'] or DASH} | {cell['truth']} | {n} | {classes.get('agent', 0)} | "
                     f"{classes.get('mixed', 0)} | {classes.get(TOO_LITTLE, 0)} | {named} | {timed} |")
    return lines + [""]
