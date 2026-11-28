"""Deleting sessions: every trace of a session, every tab of it, so that nothing of it can be found afterwards.

delete_sessions(ids, now_ms) is the one way to delete, run by the process that owns the data folder: the command line
calls it when cake is not running (delete_command.py), and the running cake calls it for POST /api/delete
(api/deletion.py), which the replay page, the settings page and `agentcake delete` use while it runs. It holds
store.LOCK, so collect, the judging and the maintenance thread wait until it is done. A visit goes whole: for the given
ids, it takes every tab session of each visit one of them names (visit_join.whole_visits: a session id the dashboard
shows, the id of any of its tab sessions, or an id kept in the visitor's browser, which also names the sessions the
collector cut from a tab after 30 minutes or 24 hours, and those can be later visits); with exact=True (the replay
page's request) only the visits the ids name, without the sessions cut from a tab. Then it:

1. checks that each chunk the chunks table gives a visit is that visit's (the chunk's header names it), then
   overwrites those bytes with zeros where they are. A chunk file is otherwise only appended to; the zeros are dead
   space like a dropped chunk's, and no row points into them. A chunk that names another visit stops everything
   before anything is changed (WipeRefused);
2. deletes its rows in one transaction with SQLite's secure_delete on (a deleted cell is zeroed, not only unlinked):
   chunks rows, open windows and 0.3.4 replay rows only through streams.drop_replay(), then every row of every other
   table with a session_id column (store.SESSION_TABLES), the sessions row and the visit's row (visits); in the
   database's own settings (what `agentcake migrate` recorded) the id becomes DELETED_MARK. In the same transaction
   the database keeps which tab sessions and visits this deletion took (schema.sql "deletions"), until nothing of it
   is left anywhere: step 4 has rewritten the database, step 5 has cleaned and rewritten every backup and step 6
   the log;
3. gives the space back the way the chunk files are compacted: space.reclaim_if_due() runs recompress.reclaim(), which
   deletes a file nothing live is in, compacts a mostly dead one and drops the stylesheets no chunk refers to (this
   hour's file stays; its dead bytes are the zeros of step 1);
4. rewrites the database file (VACUUM) and empties the write-ahead log (wal_checkpoint TRUNCATE). secure_delete does
   not reach the copies a b-tree page split leaves in unused page space, nor a deleted key kept as a divider in an
   index page; a rewritten file has neither. On a large database this takes a while;
5. deletes the same rows from each backup (delete_backups.py). A backup that cannot be cleaned is reported with its
   error and the others are cleaned all the same;
6. removes the lines of cake.log that name the ids, the visits' included, rewriting the file in place: `agentcake
   start` points the running cake's output at that file in append mode, so it goes on writing to it. A log that cannot
   be rewritten is reported (log_error).

Running it again finishes a run that was cut short: wiped chunks are recognised, each step looks again at what is
left, and a deletion the database still keeps gives its tab sessions and visits to steps 5 and 6 when the ids name
nothing in the database any more (a backup made before the upgrade to visits knows no visits). An id such a deletion
names takes only the visit it names, as exact=True does, whoever asks: finishing the replay page's deletion from the
command line never reaches the later sessions cut from its tab. The deletion is forgotten once no backup row or log
line is left and the database and every backup are rewritten with their write-ahead logs emptied (a VACUUM with no
room for its copy, or a log another connection still reads, keeps it: running it again rewrites them, Delete all
data too once no session is left). preview(ids) counts what delete_sessions(ids) would remove and changes nothing (`agentcake
delete --dry-run`). Logs outside the data folder (systemd's journal, `docker logs`) are not cake's to rewrite: cake
prints no visit data there, only, rarely, a session id in an error.
"""
import json
import os
import re
from collections import namedtuple
from contextlib import closing

from agentcake import delete_backups, delete_rows as rows, paths, replay_chunks, space, store, streams, visit_join
from agentcake.datafiles import sizes
from agentcake.storage_config import SETTINGS, now_ms as clock_ms

ID = re.compile(r"[A-Za-z0-9]+")  # the only ids collect keeps (upload.py drops every other character)
WIPED = object()  # what a chunk header read gives for bytes an earlier run overwrote with zeros
STREAM_TABLES = ("chunks", "open_chunks")  # streams.py's tables: in cake.db their rows go only through drop_replay()
Kept = namedtuple("Kept", "records tabs visits")  # the deletions the database keeps that these ids name


class WipeRefused(replay_chunks.ChunkError):
    """A chunk the database gives a visit is not that visit's chunk: nothing was changed."""


def valid_id(text):
    """Whether text can be the id of a session cake keeps: letters and digits, at most max_chars.session_id of them."""
    return isinstance(text, str) and len(text) <= sizes()["max_chars"]["session_id"] and bool(ID.fullmatch(text))


def delete_sessions(ids, now_ms=None, cfg=SETTINGS, exact=False):
    """Delete every trace of these sessions (see the module docstring); returns what was found and done."""
    ids = _checked(ids)
    now_ms = clock_ms() if now_ms is None else now_ms
    with store.LOCK:
        con = store.db()
        try:
            con.execute("PRAGMA secure_delete=ON")
            kept = _kept(con, ids)
            tabs = _tabs(con, ids, exact, kept)
            visits = rows.named(_visits_of(con, tabs), kept.visits)
            every_tab = rows.named(tabs, kept.tabs)
            found = _delete_rows(con, tabs, visits, now_ms, cfg, (ids[0], every_tab))
            reclaim = space.reclaim_if_due(con, now_ms, cfg)
            database = rows.rewrite(con)
        finally:
            con.close()
    backups = delete_backups.reports(every_tab, visits, cfg, now_ms=now_ms)
    try:
        log_lines, log_error = scrub_log(paths.log_file(), rows.named(every_tab, visits)), None
    except OSError as error:  # the lines stay until the deletion runs again
        log_lines, log_error = 0, str(error)
    if log_error is None and _rewritten(database, backups):
        _forget([ids[0], *kept.records])
    return {"sessions": found, "reclaim": reclaim, "database": database, "backups": backups, "log_lines": log_lines,
            "log_error": log_error}


def _rewritten(database, backups):
    """Whether every backup lost the rows, and the database and every backup were rewritten with their write-ahead
    logs emptied (rows.rewrite): only then is nothing of the deletion left in a file."""
    return all(backup["cleaned"] for backup in backups) and all(
        outcome["vacuumed"] and outcome["log_cleared"] for outcome in [database, *backups])


def preview(ids, cfg=SETTINGS):
    """What delete_sessions(ids) would remove, in the same shape, without changing anything (`agentcake delete
    --dry-run`)."""
    ids = _checked(ids)
    con = store.db()
    try:
        kept = _kept(con, ids)
        tabs = _tabs(con, ids, False, kept)
        visits = rows.named(_visits_of(con, tabs), kept.visits)
        found = [_found(con, sid, _chunk_refs(con, sid)) for sid in tabs]
    finally:
        con.close()
    every_tab = rows.named(tabs, kept.tabs)
    backups = delete_backups.reports(every_tab, visits, cfg, dry_run=True)
    lines = _lines_naming(paths.log_file(), rows.id_pattern(rows.named(every_tab, visits), bytes))
    return {"sessions": found, "reclaim": None, "database": None, "backups": backups, "log_lines": lines}


def scrub_log(path, ids):
    """Remove the lines of a log file that name any of ids, rewriting it in place; returns how many were removed. A
    line the running cake appends while this reads is kept (and checked); one it appends between the rewrite and the
    truncation would be lost, a window of microseconds."""
    if not os.path.isfile(path):
        return 0
    pattern = rows.id_pattern(ids, bytes)
    with open(path, "r+b") as f:
        kept, removed = _without(f.read(), pattern)
        if not removed:
            return 0
        later, removed_later = _without(f.read(), pattern)
        f.seek(0)
        f.write(kept + later)
        f.truncate()
        f.flush()
        os.fsync(f.fileno())
    return removed + removed_later


def _checked(ids):
    ids = list(dict.fromkeys(ids))  # once each, in the order given
    bad = [i for i in ids if not valid_id(i)]
    if not ids or bad:
        raise ValueError(f"not session ids: {bad!r}" if bad else "no session id given")
    return ids


def _tabs(con, ids, exact, kept):
    """The tab sessions to delete for these ids, each once (an id that names nothing stays, to be reported as such):
    each visit whole with the sessions cut from its tab (whole_visits); with exact=True, and for an id a deletion the
    database keeps names (running it again finishes that deletion, as it began), only the visit the id names."""
    finishing = set(kept.records) | set(kept.tabs) | set(kept.visits)
    if not exact and not finishing.intersection(ids):
        return visit_join.whole_visits(con, ids)
    tabs = []
    for sid in ids:
        tabs += _visit_tabs(con, sid) if exact or sid in finishing else visit_join.whole_visits(con, [sid])
    return list(dict.fromkeys(tabs))


def _visit_tabs(con, sid):
    """A visit's id, or a tab session's (its visit's), as the replay page knows it: that visit's tab sessions."""
    row = con.execute("SELECT visit_id FROM session_web WHERE session_id=?", (sid,)).fetchone()
    visit = row[0] if row and row[0] else sid
    return [tab for (tab,) in con.execute("SELECT session_id FROM session_web WHERE visit_id=? ORDER BY session_id",
                                          (visit,))] or [sid]


def _kept(con, ids):
    """The deletions the database keeps that these ids name, their tab sessions and visits together."""
    found = rows.kept(con, ids)
    return Kept([record for record, _, _ in found], [tab for _, tabs, _ in found for tab in tabs],
                [visit for _, _, visits in found for visit in visits])


def _delete_rows(con, ids, visits, now_ms, cfg, record):
    """Steps 1 and 2 for every id, and the rows of these visits, in one transaction; returns what was found of each id.
    record: (its id, every tab session) of what the database keeps until the backups and the log are clean."""
    con.execute("BEGIN IMMEDIATE")  # the write lock first: no other writer between the checks and the deletes
    try:
        refs = {sid: _chunk_refs(con, sid) for sid in ids}
        for sid, chunks in refs.items():
            _check_chunks(sid, chunks, cfg)
        found = [_found(con, sid, refs[sid]) for sid in ids]
        for sid in ids:
            _wipe(refs[sid], cfg)
            _drop(con, sid, cfg)
        rows.visit_rows(con, ids, visits)
        rows.scrub_settings(con, rows.named(ids, visits), now_ms)
        record_id, every_tab = record
        con.execute(f"INSERT OR REPLACE INTO {rows.KEPT}(id, tabs, visits, created_ms) VALUES(?,?,?,?)",
                    (record_id, json.dumps(every_tab), json.dumps(visits), now_ms))
        if any(item["found"] for item in found):
            store.mark_reclaim_due(con, now_ms)
        con.commit()
    except BaseException:
        con.rollback()
        raise
    return found


def _forget(records):
    """The deletions done everywhere: the database no longer keeps them (their cells zeroed, the log emptied)."""
    with store.LOCK, closing(store.db()) as con:
        con.execute("PRAGMA secure_delete=ON")
        for part in store.parts(records):
            con.execute(f"DELETE FROM {rows.KEPT} WHERE id IN ({','.join('?' * len(part))})", part)
        con.commit()
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def _chunk_refs(con, sid):
    return con.execute("SELECT file, byte_offset, byte_length FROM chunks WHERE session_id=? ORDER BY file, byte_offset",
                       (sid,)).fetchall()


def _found(con, sid, chunks):
    counts = rows.row_counts(con, sid)
    return {"id": sid, "found": bool(counts), "rows": counts, "chunks": len(chunks),
            "chunk_bytes": sum(length for _, _, length in chunks)}


def _check_chunks(sid, chunks, cfg):
    for rel, offset, length in chunks:
        owner = _chunk_owner(rel, offset, length, cfg)
        if owner not in (sid, WIPED, None):
            raise WipeRefused(f"The replay data at {rel}@{offset} doesn't match the chunks table for session {sid}. "
                              "Nothing was deleted.")


def _chunk_owner(rel, offset, length, cfg):
    """The session a chunk's header names; WIPED for zeros; None when the file is gone or ends before the chunk's
    header does (a file cut short by a crash: nothing of the chunk's content is there to wipe)."""
    try:
        with open(os.path.join(replay_chunks.replay_dir(cfg), rel), "rb") as f:
            f.seek(offset)
            prefix = f.read(min(length, replay_chunks.PREFIX))
            if len(prefix) < min(length, replay_chunks.PREFIX):
                return None
            if not any(prefix):
                return WIPED
            if not prefix.startswith(replay_chunks.MAGIC):
                return f"no chunk at {rel}@{offset}"
            (size,) = replay_chunks.HEADER_LENGTH.unpack(prefix[len(replay_chunks.MAGIC):])
            text = f.read(size)
            if len(text) < size:
                return None
            header = json.loads(text)
    except FileNotFoundError:
        return None
    except ValueError:  # a header that is not JSON
        return f"no chunk at {rel}@{offset}"
    return header.get("session") if isinstance(header, dict) else None


def _wipe(chunks, cfg):
    """Overwrite these chunks' bytes with zeros, file by file, flushed to disk."""
    by_file = {}
    for rel, offset, length in chunks:
        by_file.setdefault(rel, []).append((offset, length))
    for rel, spans in by_file.items():
        try:
            f = open(os.path.join(replay_chunks.replay_dir(cfg), rel), "r+b")
        except FileNotFoundError:
            continue
        with f:
            size = os.fstat(f.fileno()).st_size
            for offset, length in spans:
                f.seek(offset)
                length = min(length, max(0, size - offset))  # zeros only over bytes that exist: never extend a file
                while length > 0:
                    piece = min(length, cfg["read_block_bytes"])
                    f.write(bytes(piece))
                    length -= piece
            f.flush()
            os.fsync(f.fileno())


def _drop(con, sid, cfg):
    """Every row of one session: its streams through streams.drop_replay() (every stream it has, a stream this cake
    does not know included), then each other table with a session_id column."""
    present = {name for (name,) in con.execute("SELECT stream FROM chunks WHERE session_id=? UNION "
                                               "SELECT stream FROM open_chunks WHERE session_id=?", (sid, sid))}
    streams.drop_replay(con, sid, sorted(present | set(cfg["streams"])), cfg)
    rows.delete_plain(con, sid, skip=STREAM_TABLES)


def _visits_of(con, ids):
    """The ids of the visits these tab sessions belong to, each once."""
    if not rows.has_table(con, "visits"):
        return []
    found = []
    for part in store.parts(ids):
        found += [visit_id for (visit_id,) in con.execute(
            f"SELECT DISTINCT visit_id FROM session_web WHERE visit_id IS NOT NULL AND session_id IN "
            f"({','.join('?' * len(part))})", part)]
    return list(dict.fromkeys(found))


def _without(data, pattern):
    """(data without the lines that match, how many lines that was)."""
    kept, removed = [], 0
    for line in data.splitlines(keepends=True):
        if pattern.search(line):
            removed += 1
        else:
            kept.append(line)
    return b"".join(kept), removed


def _lines_naming(path, pattern):
    if not os.path.isfile(path):
        return 0
    with open(path, "rb") as f:
        return sum(1 for line in f if pattern.search(line))
