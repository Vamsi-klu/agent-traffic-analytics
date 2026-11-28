"""The rows of deleted sessions, the same way in the database and in each of its backups (delete.py,
delete_backups.py).

    row_counts(con, sid) -> {table: rows}      a session's rows in every table that holds any (sessions included)
    delete_plain(con, sid, skip=())            delete them, but in the tables of `skip`
    visit_rows(con, ids, visits, delete=True)  delete (or count) the visits rows of these visits or tab sessions
    scrub_settings(con, ids, now_ms)           in the database's own settings each id becomes DELETED_MARK
    rewrite(con) -> {vacuumed, log_cleared, error}   VACUUM, then empty the write-ahead log
    kept(con, ids) -> [(id, tabs, visits)]     the deletions a database still keeps (schema.sql "deletions") that name
                                               any of these ids, as a tab session, a visit or the id it was asked by
    kept_ids(con) -> [id]                      the id each of them was asked by, oldest first
    named(ids, visits), id_pattern(ids, kind), has_table(con, name)

A table that keeps a session's rows names its column session_id (store.SESSION_TABLES), so a table a later version adds
is deleted from without a change here; a backup made by an older version has fewer tables and columns, and each step
looks at what the file has.
"""
import json
import re
import sqlite3

from agentcake import store

DELETED_MARK = "deleted"  # what a deleted id becomes inside the settings cake keeps about itself
KEPT = "deletions"  # schema.sql: what a deletion took, until every backup and cake.log have lost it too


def row_counts(con, sid):
    """{table: rows} of one session in every table that holds any (sessions included); {} when there are none."""
    counts = {table: con.execute(f"SELECT COUNT(*) FROM {table} WHERE session_id=?", (sid,)).fetchone()[0]
              for (table,) in con.execute(store.SESSION_TABLES).fetchall()}
    if has_table(con, "sessions"):
        counts["sessions"] = con.execute("SELECT COUNT(*) FROM sessions WHERE id=?", (sid,)).fetchone()[0]
    return {table: n for table, n in counts.items() if n}


def delete_plain(con, sid, skip=()):
    """Delete one session's rows by key from every table that has them but `skip` (in a backup, whose chunk rows only
    point at the live files: every table it has)."""
    for (table,) in con.execute(store.SESSION_TABLES).fetchall():
        if table not in skip:
            con.execute(f"DELETE FROM {table} WHERE session_id=?", (sid,))
    if has_table(con, "sessions"):
        con.execute("DELETE FROM sessions WHERE id=?", (sid,))


def visit_rows(con, ids, visits, delete=True):
    """Delete (or with delete=False only count) the visits rows of a database that are these visits, or that are named
    after one of these tab sessions (a backup made before a late upload joined two visits). 0 without a visits table."""
    if not has_table(con, "visits"):
        return 0
    count = 0
    for part in store.parts(named(ids, visits)):
        where = f"id IN ({','.join('?' * len(part))})"
        count += con.execute(f"SELECT COUNT(*) FROM visits WHERE {where}", part).fetchone()[0]
        if delete:
            con.execute(f"DELETE FROM visits WHERE {where}", part)
    return count


def named(ids, visits):
    """The tab sessions' ids, then the visits' (a browser session id names a visit and no tab session)."""
    return list(dict.fromkeys(list(ids) + list(visits)))


def scrub_settings(con, ids, now_ms):
    if not has_table(con, "settings"):
        return
    pattern = id_pattern(ids, str)
    for key, value in con.execute("SELECT key, value FROM settings").fetchall():
        cleaned = pattern.sub(DELETED_MARK, value)  # an id is letters and digits: the JSON stays valid
        if cleaned != value:
            con.execute("UPDATE settings SET value=?, updated_ms=? WHERE key=?", (cleaned, now_ms, key))


def rewrite(con):
    """{vacuumed, log_cleared, error}. A failed VACUUM (no room on the disk for the copy) leaves the rows deleted and
    says why; running the deletion again tries again."""
    error = None
    try:
        con.execute("VACUUM")
    except sqlite3.OperationalError as e:
        error = str(e)
    busy, _, _ = con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    return {"vacuumed": error is None, "log_cleared": busy == 0, "error": error}


def kept(con, ids):
    """[(id, tabs, visits)] of the deletions this database keeps that name any of ids; [] without the table."""
    if not has_table(con, KEPT):
        return []
    asked, found = set(ids), []
    for record_id, tabs, visits in con.execute(f"SELECT id, tabs, visits FROM {KEPT} ORDER BY created_ms, id"):
        tabs, visits = json.loads(tabs), json.loads(visits)
        if asked & ({record_id} | set(tabs) | set(visits)):
            found.append((record_id, tabs, visits))
    return found


def kept_ids(con):
    """The id each deletion this database still keeps was asked by, oldest first; [] without the table."""
    if not has_table(con, KEPT):
        return []
    return [record_id for (record_id,) in con.execute(f"SELECT id FROM {KEPT} ORDER BY created_ms, id")]


def id_pattern(ids, kind):
    """Any of the ids as a whole word (not inside a longer id), as a str or a bytes pattern."""
    alternatives = "|".join(map(re.escape, ids))
    pattern = f"(?<![A-Za-z0-9])(?:{alternatives})(?![A-Za-z0-9])"
    return re.compile(pattern.encode() if kind is bytes else pattern)


def has_table(con, name):
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None
