"""When a session's soft environment traces count (rule 4 of verdict.py): a soft trace needs company.

    counts(soft, hard, says_agent, settings) -> bool

soft: the session's soft hits; hard: its hard hits (automation and spoofing that overrule, and the other hard traces);
says_agent: the behaviour model judged an agent and no assistive tool made that doubtful; settings: verdict.json.

A rule outside every family counts with another hit outside every family that is not weak, or with agent
behaviour; a family's hit is no company for it (the DevTools-protocol leak beside a Chromium-only brand list, say,
stays alone). The rules of one family (env_rules.json legend.families) are one kind of evidence however many of them
hold: they count with agent behaviour, or with a hit of a rule outside the family whose kind and id are not among
what the family's own collisions leave too (verdict.json families); a hit of another family counts only when that
family's collisions do not leave this one's hits either, so two families back each other or neither. The
rules for a computer passing as a phone or tablet are such a family: Chrome DevTools' device emulation and user-agent
switchers, which people use, make all of them hold and leave other spoofing traces and the DevTools-protocol leak. So
are the rules for a browser that draws in software or reports only the Chromium brand: a person's virtual machine
without a GPU running a Linux distribution's Chromium holds them at once, and DevTools adds the DevTools-protocol leak.
A family's hits never take company away from the other rules, so adding one can only add an Agent where a trace of
another kind stood beside it, and a session with no family hit is judged exactly as before.
"""


def counts(soft, hard, says_agent, settings):
    """Whether the soft hits count (see the module docstring)."""
    hits = list(soft) + list(hard)
    others = [found for found in hits if not found.family]
    if any(not found.family for found in soft) and (len({found.rule for found in others}) > 1 or says_agent):
        return True
    families = settings["families"]
    for family in {found.family for found in soft if found.family}:
        own = [found for found in soft if found.family == family]
        if says_agent or any(_backs(families, family, own, found) for found in hits if found.family != family):
            return True
    return False


def _backs(families, family, own, found):
    """Whether a hit outside the family backs it: one the family's collisions do not leave too, and, from another
    family, only when that family's collisions do not leave this one's hits either (two families back each other or
    neither)."""
    if not _foreign(families[family], found):
        return False
    return found.family is None or any(_foreign(families[found.family], mine) for mine in own)


def _foreign(alike, found):
    return found.kind not in alike["kinds"] and found.rule not in alike["rules"]
