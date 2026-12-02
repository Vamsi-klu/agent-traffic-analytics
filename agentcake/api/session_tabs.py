"""A session of more than one tab, as its page shows it (GET /api/session/<id>).

A session spans its browser's tabs (tabs.py). Each tab session is judged on its own, and the page shows each tab as
PostHog's replay shows each window of a recording. Beside what a session of one tab has (session.py), the answer has:
    tabs         each tab session in the order it opened, as session.seen() reads it on the session's clock: its id (its
                 replay's ?tab=), its tab number, when its recording starts and ends, its own verdict, agent and how
                 sure, its own summary and reasons, its own track (who acted when, its hand-offs) and its replay
    follow       which tab the replay shows at each moment while it follows the visitor: PostHog's segmenter
                 (segmenter.py) over each tab's activity (activity.times: the pages opened and the visitor's input) and
                 the first and last moment its replay holds
    verdict_tab  the tab the verdict rests on: of the tabs whose own verdict is the session's, the surest (one with
                 enough evidence before one on thin evidence, which counts for nothing beside it; then the highest
                 percent; the first of equals); the page's summary, layers and percent are its
    named_tab    the tab an address from before sessions spanned tabs named, when it is one of these: the page opens
                 with it picked
The rest is read over all its tabs: the title tells who acted, in all of them and in time order (session.title); the
timeline holds every tab's runs and hand-offs, with a Human + agent session's hand-offs from one tab to another (where
the actor changes from one tab's run to another tab's: no judge marks those, as each tab is judged on its own); the
pages, the actions and the server half are every tab's in time order, each with its tab's number (the server half's
network is the first tab's that has one); replay is the first tab's, with the session's clock (epoch_ms).

    detail(con, summary, parts, named) -> SessionDetail   summary: the session's row (rows.py); parts: tabs.parts()
"""
import bisect
import json

from agentcake import activity, streams
from agentcake.api import actions, answers, replay, segmenter, server_half, tabs, visits
from agentcake.api import session as one_tab
from agentcake.api.segmenter import Event
from agentcake.session_replay import STREAM

RAW = "raw"  # the stream cake.js's raw input records are kept in (upload.RECORD_FIELDS)
HUMAN_AGENT, UNSURE, HUMAN, AGENT = "human_agent", "unsure", "human", "agent"
TAB_REPLAY = ("start_ms", "start_url", "chunks", "missing")  # a tab's own part of a replay's info (web: TabReplay)


def detail(con, summary, parts, named):
    epoch, length = tabs.clock(parts)
    shown = [_seen(con, part, epoch, length) for part in parts]
    rests = _verdict_tab(parts, shown, summary["verdict"])
    acting = _acting(parts, summary["verdict"])
    moments = _crossings(shown, acting) if summary["agent_turns"] == HUMAN_AGENT else {}
    crossed = {index: [{"at_ms": _at(t, epoch, length), "to": who} for t, who, _ in found]
               for index, found in moments.items()}
    handoffs = [handoff for index, one in enumerate(shown) for handoff in one.handoffs + crossed.get(index, [])]
    pages = _in_time([dict(page, tab=part.tab) for part, one in zip(parts, shown) for page in one.pages])
    body = {"session": dict(summary, duration_ms=length, pages=len(pages),
                            share=actions.share([action for one in shown for action in one.found])),
            "title": _title(con, summary, parts, shown, rests, acting, moments),
            "summary": shown[rests].summary,
            "percent": shown[rests].percent,
            "timeline": {"duration_ms": length,
                         "segments": _in_time([segment for one in shown for segment in one.segments], "start_ms"),
                         "handoffs": _in_time(handoffs)},
            "pages": pages,
            "layers": shown[rests].layers,
            "actions": _actions(parts, shown, epoch),
            "replay": shown[0].replay,
            "server": _server(parts, shown),
            "tabs": [_tab(part, one, epoch, length, crossed.get(index, []))
                     for index, (part, one) in enumerate(zip(parts, shown))],
            "follow": _follow(con, parts, epoch, length),
            "verdict_tab": parts[rests].id}
    if named in {part.id for part in parts}:
        body["named_tab"] = named
    return body


def _seen(con, part, epoch, length):
    own = {"verdict": part.verdict, "agent_turns": part.turns, "evidence": part.evidence,
           "agent": visits.agent_of(part.verdict, part.detail)}
    return one_tab.seen(con, part.id, own, epoch, length, _at(tabs.end_of(part), epoch, length))


def _at(t, epoch, length):
    """A moment (epoch ms) on the session's clock: whole ms inside 0 … length."""
    return int(min(length, max(0, t - epoch)))


def _in_time(items, key="at_ms"):
    """In time order; of one moment, in the order given (the tabs' order)."""
    return sorted(items, key=lambda item: item[key])


def _verdict_tab(parts, shown, verdict):
    """The index of the tab the verdict rests on (see the module docstring)."""
    matching = [index for index, part in enumerate(parts) if part.verdict == verdict] or list(range(len(parts)))
    return max(matching, key=lambda index: (parts[index].evidence != one_tab.THIN, shown[index].percent or 0, -index))


def _acting(parts, verdict):
    """The indexes of the tabs whose runs tell who acted: a Script bot's only in a session of Script bots (a bot decides
    a session only when every tab is one, and one tab's story leaves its bot's runs out: session.seen)."""
    return {index for index, part in enumerate(parts) if part.verdict != one_tab.BOT or verdict == one_tab.BOT}


def _title(con, summary, parts, shown, rests, acting, moments):
    """Who acted, in one line, over the acting tabs' turns in time order (session.title with the session's merged
    class: a session on thin evidence says why its tabs were); an agent acted when it acted in any tab. Within a tab its
    turns are the ones its own judge handed over (session.told, as a session of one tab tells them); from one tab to
    another every change is told, a turn cut where another tab's actor handed it back (moments: _crossings()), as the
    timeline marks it. Each turn's agent is its tab's own (session.title's agents): a named agent is one agent in every
    tab, an unnamed one only within its tab."""
    merged = con.execute("SELECT verdict_class FROM visits WHERE id=?", (summary["id"],)).fetchone()[0]
    told = sorted((((turn["start"], turn["end"], turn["who"]), _agent_of(part))
                   for index, (part, one) in enumerate(zip(parts, shown)) if index in acting
                   for turn in _cut(one_tab.told(one.runs, one.judged), moments.get(index, ()))),
                  key=lambda item: item[0])  # by the turn alone: tabs' turns of one moment keep the tabs' order
    lead = summary["agent"] or next((visits.who_of(part.verdict, part.detail) for part in parts
                                     if part.verdict == summary["verdict"]), None)
    return one_tab.title(summary["verdict"], summary["agent_turns"], merged, lead,
                         [run for run, _ in told], summary["evidence"], why=shown[rests].why,
                         agent_acted=any(one.agent_acted for one in shown), agents=[agent for _, agent in told])


def _agent_of(part):
    """(who, identity) of a tab's agent: its name; for an agent no name fits, what its evidence shows (visits.who_of)
    and its tab."""
    name = visits.agent_of(part.verdict, part.detail)
    return (name, name) if name else (visits.who_of(part.verdict, part.detail), part.tab)


def _called(part):
    """A tab's agent as the session list's rows give one: its name, label, category, operator and form
    (visits.session_agent_fields)."""
    return visits.session_agent_fields(visits.called_of(part.verdict, part.detail))


def _crossings(shown, acting):
    """{tab index: [(t, who, by an action)]}: where the actor changes from one acting tab to another (unsure runs and
    actions skipped), on the tab the new actor acts in. A tab's own change of actor (_starts()) is its judge's to mark:
    the turn moves at the judge's moment, with no mark from here. Another run start of another actor in another tab
    takes the turn over at its start. An actor's own actions keep the turn where it is. Once every run of the actor who
    has the turn has ended, in whichever tab, the first action of another actor in another tab takes the turn back (a
    human's run in one tab can hold an agent's run in another, and the human's later actions begin no run); an action
    before then is no hand-off: they acted side by side."""
    events = []
    for index, one in enumerate(shown):
        if index in acting:
            events += _starts(one, index)
            events += [(action.t, 1, action.who, index, action.t, False) for action in one.found
                       if action.kind != actions.OPEN and action.who in (HUMAN, AGENT)]
    found, current, ends = {}, None, {}  # who has the turn, in which tab; each actor's latest run end so far
    for t, is_action, who, index, end, own in sorted(events):
        ends[who] = max(ends.get(who, end), end)
        if current is not None:
            was, tab = current
            if who == was:
                current = current if is_action else (who, index)
                continue
            if index != tab and not own:
                if is_action and t <= ends[was]:
                    continue  # side by side
                found.setdefault(index, []).append((t, who, bool(is_action)))
        current = (who, index)
    return found


def _starts(one, index):
    """A tab's runs with an action as turn events (t, 0, who, tab, end, own); a run without one (its actor only moved
    the pointer) is no turn, as its judge tells none. When the tab's timeline marks its own hand-offs, a run whose actor
    differs from the tab's previous run's is the tab's own change: it begins at its judge's moment (one.judged, to the
    fraction of a millisecond: after the previous run's end, at most at this run's end), or at its start for a verdict
    kept before the judge kept them (its timeline then marks run starts). Any other run begins at its start."""
    marks = None if one.judged is None else sorted((handoff["t"], handoff["to"]) for handoff in one.judged)
    acted = sorted(action.t for action in one.found if action.kind != actions.OPEN)
    out, before = [], None
    for t_start, t_end, who in one.runs:
        first = bisect.bisect_left(acted, t_start)
        if who == UNSURE or first == len(acted) or acted[first] > t_end:
            continue
        own = None
        if one.handoffs and before is not None and who != before[0]:
            own = t_start if marks is None else next((t for t, to in marks if to == who and before[1] < t <= t_end),
                                                     None)
        out.append((t_start if own is None else own, 0, who, index, t_end, own is not None))
        before = (who, t_end)
    return out


def _cut(turns, moments):
    """A tab's turns (session.told), each cut where another tab's actor handed the turn back to its actor (a moment of
    _crossings() inside it: told() joins one actor's runs across an unsure stretch), and a turn of its own for a return
    by an action that no turn of that actor holds (after the tab's last run): the title tells each return, as the
    timeline marks it."""
    out = []
    for turn in turns:
        start = turn["start"]
        for t in sorted(t for t, who, _ in moments if who == turn["who"] and turn["start"] < t <= turn["end"]):
            out.append(dict(turn, start=start, end=t))
            start = t
        out.append(dict(turn, start=start))
    out += [{"who": who, "start": t, "end": t, "agent": None} for t, who, by_action in moments
            if by_action and not any(turn["who"] == who and turn["start"] <= t <= turn["end"] for turn in turns)]
    return out


def _actions(parts, shown, epoch):
    """Every action of every tab, in time order, the first max_actions of them."""
    listed = [dict(action, tab=part.tab) for part, one in zip(parts, shown)
              for action in actions.listed(one.found, one.path_of, epoch)]
    return _in_time(listed)[:answers.numbers()["max_actions"]]


def _server(parts, shown):
    """The server half of every tab: its rows in time order, each with its tab's number, and the note over them all."""
    rows = _in_time([dict(row, tab=part.tab) for part, one in zip(parts, shown) for row in one.server["pages"]])
    return {"pages": rows, "network": next((one.server["network"] for one in shown if one.server["network"]), None),
            "note": server_half.note(len(rows), sum(one.page_views for one in shown))}


def _tab(part, one, epoch, length, crossed):
    return {"id": part.id, "tab": part.tab, "start_ms": _at(part.epoch, epoch, length),
            "end_ms": _at(tabs.end_of(part), epoch, length), "verdict": part.verdict, "evidence": part.evidence,
            "agent_turns": part.turns, **_called(part), "certainty": visits.certainty_of(part.verdict, part.detail),
            "percent": one.percent,
            "summary": one.summary, "layers": one.layers, "segments": one.segments,
            "handoffs": _in_time(one.handoffs + crossed),
            "replay": {key: one.replay[key] for key in TAB_REPLAY}}


def _follow(con, parts, epoch, length):
    """[FollowStretch]: the segmenter's schedule over the tabs' activity, on the session's clock (see the module
    docstring); a stretch no tab's events cover stays with the tab before it (segmenter.schedule), the first tab when
    none came before."""
    events = []
    for part in parts:
        held = replay.windows(con, part.id)
        if held:  # the first and the last moment its replay holds: its first page, and its recording's end
            (_, first, _), (_, _, last) = held[0], held[-1]
            events += [Event(first, part.id, True), Event(last, part.id, False)]
        events += [Event(t, part.id, True) for t in _activity(con, part.id)]
    stretches = segmenter.schedule(segmenter.segments(events, epoch, epoch + length))
    return [{"tab": tab or parts[0].id, "start_ms": _at(start, epoch, length), "end_ms": _at(end, epoch, length)}
            for tab, start, end in stretches]


def _activity(con, session_id):
    """activity.times() of one tab session: its page starts and its visitor's input (rrweb's for a 0.3.x recording)."""
    raw = [record for record in (json.loads(text) for _, _, text in streams.read_events(con, session_id, [RAW]))
           if actions.raw_type(record) is not None]  # another type is no input: without others, rrweb's input counts
    rrweb = [] if raw else [json.loads(text) for _, _, text in streams.read_events(con, session_id, [STREAM])]
    return activity.times(raw, rrweb, activity.page_starts(con, session_id))
