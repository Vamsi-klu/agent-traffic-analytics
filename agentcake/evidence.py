"""One session's evidence for the verdict, read from the database: what verdict.judge() takes.

    session_evidence(con, session_id, c=None, now_s=None) -> (evidence, raw, rrweb)

The evidence keys are agentcake/detect/verdict.py's. Each comes from what collect kept and the server
half:
  pages        one per page view, in env_signals' page order: when it began (its first batch), whether it was
               prerendered and then shown (the page record cake.js sends, its own visibility and that of the raw
               records), and the Sec-Purpose of the request that opened it (the page's server half: srv.body through
               batches.token_id; not a half the upload that brought it does not share a User-Agent with,
               srv.ua_match 0: a shared cache gave the visitor a page, and its token, made for another requester,
               edge_token.py)
  env          env_rules.evaluate() of env_signals.from_cake(the visit's batches, its requests' facts, each page
               view's server half or matched log-imported page request read back as request headers)
  marks        markers.turn_spans() of those signals: when an agent product's indicator said its agent was working
  user_agents, platform   verdict_identity.claims_from_signals() of those signals; the page's User-Agent also from
               the batches' ua field (sessions.ua: the only one a cake 0.3.4 visit sends)
What verdict.py's rule 0 leaves out (a page prerendered and never shown; a prefetch's server half) is left out of
every key here, not only of the environment hits: such a page's User-Agent, records (its visit-wide frames record
too), uploads and indicator spans, a prefetch's page request (its token or its log line).
  signatures   collector: the best Web Bot Auth result collect kept with a request (facts "wba", collect.py);
               server: a page request's Signature-Agent, a claim only (the token keeps no signature to check)
  network      the lists.match_ip() fields kept with the visit's requests: the latest that had an address
  visits       when the earlier sessions from the same network began (the requests' net_hash)
  touch        touch_device.claimed() of the signals' pages: the browser says it is a phone or tablet (its
               environment record says mobile, or there is a coarse pointer and no fine one); without any
               environment record, its User-Agent's device type (web_device.py) is a phone's or a tablet's
  touch_fits   touch_device.fits() of them: every environment record is a real phone's or tablet's
  touch_failed touch_device.failed_checks() of them: the checks of a real phone or tablet the records fail, with
               their facts (what the verdict says of a phone that stays a Human on limited evidence)
  mode         "server" when server mode is on (public_listen), else "local": every visit comes from 127.0.0.1
  weak         weak.facts() of the signals, requests and raw records, with how many sessions came from the same
               address (its salted ip_hash) within the weak same_address window
  address_check   address_check.check() at the session's last upload, when it has an address (server mode). When it
               says the address is a CDN's, the session is judged as if it had none: no network, no
               earlier visits from it, no same-address count, no country, and no network classes for the
               environment rules
raw: the raw stream's records (the behaviour model's input), as visit_batches.raw_record() reads them (a field of
another type than cake.js sends left out), each with the page view it was recorded on (pg, as the evaluation's
sessions give it: the model's checks of one page read it); rrweb: only when the session recorded no raw input at all
(cake 0.3.x recordings), the rrweb events.
A record without a time is left out: the behaviour model orders by it. A cake 0.3.4
visit has one page view (None), and its server half is the session's first srv row (0.3.4 kept no page view to link
it to).
"""
import json

from agentcake import address_check, session_replay, streams, visit_batches, web_device
from agentcake.config import load_cfg
from agentcake.datafiles import load
from agentcake.detect import (env_rules, env_signals, httpsig, markers, touch_device, verdict, verdict_identity,
                              weak, webbotauth)
from agentcake.detect.shapes import object_of
from agentcake.storage_config import now_ms as clock_ms
from agentcake.units import MS_PER_S

HEADERS = load("data/edge.json")["headers"]
# The server half's token fields (edge_token.request_facts) and the request header each one holds.
TOKEN_HEADERS = ((("ua",), "user_agent"), (("al",), "accept_language"), (("ch", "ua"), "sec_ch_ua"),
                 (("ch", "pf"), "sec_ch_ua_platform"), (("ch", "mb"), "sec_ch_ua_mobile"),
                 (("sf", "s"), "sec_fetch_site"), (("sf", "m"), "sec_fetch_mode"), (("sf", "d"), "sec_fetch_dest"),
                 (("sf", "u"), "sec_fetch_user"), (("sp",), "sec_purpose"))  # protocol: the token payload's format
TOKEN_PURPOSE, TOKEN_SIGNATURE, TOKEN_SIGNATURE_AGENT = "sp", "sg", "a"  # protocol: token payload fields
MATCH_IP_FIELDS = ("range", "range_id", "range_kind", "operator", "verifies", "ranges", "cloud", "cdn", "relay")
WEB_BOT_AUTH = "wba"  # the request facts key collect.py keeps a Web Bot Auth result under
VERIFICATION_FIELDS = ("outcome", "code", "signer", "keyid", "label", "via", "claimed", "facts")
PAGE_RECORD = "page"
PRERENDER_NAV = "prerender"  # protocol: the page record's nav (PerformanceNavigationTiming.type) of a prerender
SHOWN = 1  # protocol: cake.js's vs field, 1 while the page is visible
VISIBLE = "visible"  # protocol: the page record's vis (document.visibilityState) of a page being shown
ENV_RECORD = "env"  # protocol: the environment record, whose env.visibilityState is the page's at that moment
TOUCH_DEVICES = ("Mobile", "Tablet")  # protocol: web_device.device_type()'s names of a phone and a tablet
SERVER_MODE, LOCAL_MODE = "server", "local"
RAW_TIME, RRWEB_TIME = "t", "timestamp"  # protocol: the time field of a raw record (cake.js) and of an rrweb event


def session_evidence(con, session_id, c=None, now_s=None):
    """(evidence, raw, rrweb) of one stored session (see the module docstring)."""
    c = c or load_cfg()
    batches = visit_batches.batches(con, session_id)
    halves = _server_halves(con, session_id)
    pages, page_requests = _pages(batches, halves, visit_batches.log_page_requests(con, session_id))
    left_out, no_server, _ = verdict.exclusion(pages, verdict.load_settings())  # rule 0: what no layer reads
    views = env_signals.cake_page_order(batches)
    unseen, unserved = {views[index] for index in left_out}, {views[index] for index in left_out | no_server}
    signals = env_signals.from_cake(batches, visit_batches.collect_requests(con, session_id, unseen), page_requests,
                                    left_out=unseen)
    claims = verdict_identity.claims_from_signals(signals, left_out, no_server)
    shown = [page for index, page in enumerate(signals["pages"]) if index not in left_out]
    served = {pv: half for pv, half in halves.items() if pv not in unserved}
    batch_ua = _first_ua(con, session_id, unseen)
    if batch_ua and batch_ua not in claims["user_agents"]["page"]:
        claims["user_agents"]["page"].append(batch_ua)
    facts = _facts(con, session_id, unseen, unserved)
    stored = _timed(_on_page(streams.read_events(con, session_id, ["raw"], with_page=True)), RAW_TIME)
    raw = [visit_batches.raw_record(record) for record in stored if record["pg"] not in unseen]
    rrweb = None if stored else _timed((json.loads(text) for text in session_replay.rrweb_texts(con, session_id)),
                                       RRWEB_TIME)
    mode = SERVER_MODE if c.get("public_listen") else LOCAL_MODE
    network = _network(facts)
    checked = _address_check(con, session_id, network, mode)
    doubted = checked["misconfigured"]  # the address read is the front door's: judged as if there were none
    found = weak.facts(dict(signals, pages=shown), facts, raw, local=mode == LOCAL_MODE)  # rule 0's pages only
    if doubted:
        network, found["country"] = None, None
        (signals.get("collect") or {}).pop("ip_classes", None)
    evidence = {"mode": mode, "pages": pages,
                "user_agents": claims["user_agents"], "platform": claims["platform"],
                "signatures": _signatures(facts, served, now_s if now_s is not None else clock_ms() / MS_PER_S),
                "network": network, "rdns": None, "env": env_rules.evaluate(signals),
                "marks": markers.turn_spans(dict(signals, pages=shown)),
                "touch": touch_device.claimed(shown) or _named_touch(shown, claims["user_agents"]["page"]
                                                                     or claims["user_agents"]["collector"]),
                "touch_fits": touch_device.fits(shown),
                "touch_failed": touch_device.failed_checks(shown),
                "visits": [] if doubted else _visits(con, session_id, facts),
                "address_check": checked,
                "weak": dict(found, address_sessions=None if doubted else _address_sessions(con, session_id, facts))}
    return evidence, raw, rrweb


def _address_check(con, session_id, network, mode):
    """address_check.check() at the session's last upload when the session has an address to doubt (server mode);
    else nothing to say."""
    if mode == LOCAL_MODE or network is None:
        return dict(address_check.NOTHING)
    (last_ms,) = con.execute("SELECT MAX(recv_ms) FROM requests WHERE session_id=?", (session_id,)).fetchone()
    return address_check.check(con, last_ms)


def _server_halves(con, session_id):
    """{page view: token payload}: each page view's first linked server half; a 0.3.4 visit's under None. A page view
    that reused another one's token (the browser showed it a stored copy) has no server half of its own; a token
    kept before 0.4.0 names no page view and stays with every page view linked to it."""
    halves = {}
    for pv, body in con.execute("SELECT b.pv, s.body FROM batches b JOIN srv s ON s.id = b.token_id WHERE "
                                "b.session_id=? AND (s.pv IS NULL OR s.pv = b.pv) AND s.ua_match IS NOT 0 "
                                "ORDER BY b.pv, b.seq", (session_id,)):
        if pv not in halves and _payload(body) is not None:
            halves[pv] = _payload(body)
    if not halves:
        first = con.execute("SELECT body FROM srv WHERE session_id=? AND ua_match IS NOT 0 ORDER BY page_ms, recv_ms "
                            "LIMIT 1", (session_id,)).fetchone()
        if first and _payload(first[0]) is not None:
            halves[None] = _payload(first[0])
    return halves


def _payload(body):
    """A kept token's payload, or None for a body over sizes.json's cap, which edge_token keeps as {} (a site's own
    middleware can sign more than the cap keeps), or one cut short before it did: no server half, so a page request
    from the site's log stands for the page."""
    try:
        payload = json.loads(body)
    except ValueError:
        return None
    return payload if isinstance(payload, dict) and payload else None


def _token_headers(payload):
    """A server half's request headers, as env_signals reads a page request: {header name: value}."""
    out = {}
    for path, role in TOKEN_HEADERS:
        value = payload
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        if isinstance(value, str):  # a header is text: a value of another shape was no header
            out[HEADERS[role]] = value
    return out


def _pages(batches, halves, log_pages=None):
    """(the pages' facts in env_signals' page order, {page view: page request} for env_signals.from_cake)."""
    by_view = {batch["pv"]: batch for batch in batches}
    pages = []
    for pv in env_signals.cake_page_order(batches):
        batch = by_view[pv]
        record = next((x for x in batch.get("x") or [] if x.get("ty") == PAGE_RECORD), {})
        prerendered = record.get("prerendering") is True or record.get("nav") == PRERENDER_NAV
        shown = (not prerendered or record.get("vis") == VISIBLE  # a page record made once the prerender was shown
                 or any(item.get("vs") == SHOWN for item in batch.get("r") or [])
                 or any(x.get("ty") == ENV_RECORD and isinstance(x.get("env"), dict)
                        and x["env"].get("visibilityState") == VISIBLE for x in batch.get("x") or []))
        purpose = object_of(halves.get(pv)).get(TOKEN_PURPOSE)
        purpose = purpose if isinstance(purpose, str) else None
        pages.append({"t": batch.get("t"), "sp": purpose, "prerendered": prerendered, "shown": shown})
    requests = dict(log_pages or ())
    requests.update({pv: {"headers": _token_headers(payload)} for pv, payload in halves.items()})
    return pages, requests


def _signatures(facts, halves, now_s):
    """{"collector": the best Web Bot Auth result of the requests, "server": a page request's claim}."""
    out, order = {}, webbotauth.OUTCOME_ORDER
    for fact in facts:
        found = fact.get(WEB_BOT_AUTH)
        if found and ("collector" not in out or order.index(found["outcome"]) > order.index(out["collector"].outcome)):
            out["collector"] = webbotauth.Verification(**{name: found.get(name) for name in VERIFICATION_FIELDS})
    claim = next((agent for half in halves.values()
                  for agent in [object_of(object_of(half).get(TOKEN_SIGNATURE)).get(TOKEN_SIGNATURE_AGENT)]
                  if isinstance(agent, str) and agent), None)  # a field of another shape claims nothing
    if claim:
        request = httpsig.Request("GET", "https", "", "/", [(HEADERS["signature_agent"], claim)])
        out["server"] = webbotauth.verify_request(request, {}, now_s)  # no signature: always a claim (declared)
    return out


def _network(facts):
    looked_up = [fact for fact in facts if "range_id" in fact]
    return {name: looked_up[-1].get(name) for name in MATCH_IP_FIELDS} if looked_up else None


def _visits(con, session_id, facts):
    """When the earlier sessions from this session's network began (ms), oldest first."""
    net_hash = next((fact["net_hash"] for fact in reversed(facts) if fact.get("net_hash")), None)
    if not net_hash:
        return []
    rows = con.execute("SELECT DISTINCT s.start_ms FROM requests r JOIN sessions s ON s.id = r.session_id WHERE "
                       "r.session_id != ? AND json_extract(r.facts, '$.net_hash') = ? AND s.start_ms < "
                       "(SELECT start_ms FROM sessions WHERE id = ?) ORDER BY s.start_ms",
                       (session_id, net_hash, session_id))
    return [start for (start,) in rows]


def _on_page(events):
    """The records of streams.read_events(..., with_page=True), each with the page view it was stored under (None
    for one stored without: a field pg of its own is no page cake.js names)."""
    for _, _, text, page in events:
        record = json.loads(text)
        yield dict(record, pg=page) if isinstance(record, dict) else record


def _named_touch(shown, user_agents):
    """A phone or a tablet by its User-Agent (web_device's device type, PostHog's), when no page kept recorded its
    environment (a cake 0.3.4 visit, a page left before its snapshot): the evaluation's replay-only sessions take
    theirs from the device too. user_agents: the kept pages' (with the session's batch User-Agent), or without any,
    their uploads' (a page left out takes the batch User-Agent with it)."""
    if any(page.get("env") for page in shown):
        return False
    return any(isinstance(ua, str) and web_device.device_type(ua) in TOUCH_DEVICES for ua in user_agents)


def _first_ua(con, session_id, unseen):
    """The session's batch User-Agent (sessions.ua: the first a batch gave), unless rule 0 leaves a page out: which
    page gave it is not kept, and the pages' own records say their User-Agents."""
    if unseen:
        return None
    return (con.execute("SELECT ua FROM sessions WHERE id=?", (session_id,)).fetchone() or (None,))[0]


def _facts(con, session_id, unseen, unserved):
    """The facts of the session's requests in the order they came, but those of a page rule 0 leaves out: its
    uploads, and a log-imported page request whose server half is not used (a prefetch's)."""
    out = []
    for pv, text in con.execute("SELECT pv, facts FROM requests WHERE session_id=? ORDER BY recv_ms, rowid",
                                (session_id,)):
        facts = json.loads(text)
        if pv in (unserved if facts.get("source") == visit_batches.LOG_SOURCE else unseen):  # None: a legacy view
            continue
        out.append(facts)
    return out


def _timed(records, field):
    return [r for r in records if isinstance(r, dict) and isinstance(r.get(field), (int, float))
            and not isinstance(r.get(field), bool)]


def _address_sessions(con, session_id, facts):
    """How many sessions (this one too) came from this session's address within the same_address window, or None
    when its address was not seen (local mode, no load balancer)."""
    ip_hash = next((fact["ip_hash"] for fact in reversed(facts) if fact.get("ip_hash")), None)
    if not ip_hash:
        return None
    window_ms = load("data/verdict.json")["weak"]["same_address"]["window_s"] * MS_PER_S
    return con.execute("SELECT COUNT(DISTINCT session_id) FROM requests WHERE json_extract(facts, '$.ip_hash') = ? "
                       "AND recv_ms BETWEEN (SELECT end_ms FROM sessions WHERE id = ?) - ? "
                       "AND (SELECT end_ms FROM sessions WHERE id = ?)",
                       (ip_hash, session_id, window_ms, session_id)).fetchone()[0]
