"""录像、原始证据和人工结论分开保存。所有手次只在这里转换一次 ID。"""

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import vision
from .draft import Slot
from .vision import NAMES, ROSTER

DEFAULT_DB = Path(os.getenv("LOCALAPPDATA", Path.home())) / "yys-iMaster" / "history.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS recordings(
 id INTEGER PRIMARY KEY, digest TEXT UNIQUE NOT NULL, path TEXT NOT NULL,
 player TEXT, team TEXT, patch TEXT, played TEXT, duration_ms INTEGER, frames INTEGER,
 status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS matches(
 id INTEGER PRIMARY KEY, recording_id INTEGER REFERENCES recordings(id), seq INTEGER,
 start_ms INTEGER, end_ms INTEGER, mode TEXT, result TEXT, manual INTEGER DEFAULT 0,
 UNIQUE(recording_id,seq));
CREATE TABLE IF NOT EXISTS picks(
 match_id INTEGER REFERENCES matches(id), slot INTEGER, side INTEGER, unit TEXT,
 method TEXT, PRIMARY KEY(match_id,slot,side));
CREATE TABLE IF NOT EXISTS observations(
 match_id INTEGER, slot INTEGER, side INTEGER, ms INTEGER, raw TEXT, score REAL, method TEXT,
 crop BLOB, FOREIGN KEY(match_id,slot,side) REFERENCES picks(match_id,slot,side));
CREATE TABLE IF NOT EXISTS templates(
 match_id INTEGER, slot INTEGER, side INTEGER, icon BLOB,
 PRIMARY KEY(match_id,slot,side), FOREIGN KEY(match_id,slot,side) REFERENCES picks(match_id,slot,side));
CREATE INDEX IF NOT EXISTS evidence_slot ON observations(match_id,slot,side);
CREATE TABLE IF NOT EXISTS studies(
 match_id INTEGER PRIMARY KEY REFERENCES matches(id) ON DELETE CASCADE,
 transcript TEXT, opening TEXT, storyboard BLOB, lesson TEXT, model TEXT);
CREATE TABLE IF NOT EXISTS comparisons(
 digest TEXT PRIMARY KEY, report TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS model_calls(
 id INTEGER PRIMARY KEY, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 run TEXT NOT NULL, stage TEXT NOT NULL, model TEXT NOT NULL, recording_id INTEGER,
 match_ids TEXT, status TEXT NOT NULL, http_status INTEGER,
 input_tokens INTEGER, output_tokens INTEGER, total_tokens INTEGER,
 cached_tokens INTEGER, reasoning_tokens INTEGER, image_tokens INTEGER);
CREATE INDEX IF NOT EXISTS calls_source ON model_calls(recording_id,id);
CREATE TABLE IF NOT EXISTS model_rates(
 model TEXT PRIMARY KEY, currency TEXT NOT NULL,
 input_rate REAL NOT NULL, cached_rate REAL NOT NULL, output_rate REAL NOT NULL);
"""


def unit(name):
    return ROSTER[name][0] if name else None


@contextmanager
def library(path=DEFAULT_DB):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        yield db
    finally:
        db.close()


def start(db, path, digest, duration, player="", team="", patch="", played=""):
    with db:
        row = db.execute("SELECT id,status FROM recordings WHERE digest=?", (digest,)).fetchone()
        if row:
            db.execute("UPDATE recordings SET path=? WHERE id=?", (str(path), row["id"]))
            if row["status"] == "done":
                return row["id"], False
            db.execute("UPDATE recordings SET status='running' WHERE id=?", (row["id"],))
            return row["id"], True
        rid = db.execute(
            """INSERT INTO recordings
            (path,digest,duration_ms,player,team,patch,played,status)
            VALUES (?,?,?,?,?,?,?,'running')""",
            (str(path), digest, duration, player, team, patch, played),
        ).lastrowid
        return rid, True


def store(db, rid, seq, g):
    with db:
        cur = db.execute(
            """INSERT INTO matches(recording_id,seq,start_ms,end_ms,mode,result)
          VALUES (?,?,?,?,?,?) ON CONFLICT(recording_id,seq) DO NOTHING""",
            (rid, seq, g.start_ms, g.end_ms, g.mode, g.result),
        )
        if not cur.rowcount:
            return
        mid = cur.lastrowid
        for n, pair in enumerate(g.slots):
            for side, s in enumerate(pair):
                name, how = s.choice()
                key = (mid, n, side)
                db.execute("INSERT INTO picks VALUES(?,?,?,?,?)", (*key, unit(name), how))
                db.executemany(
                    "INSERT INTO observations VALUES(?,?,?,?,?,?,?,?)",
                    [(*key, r.ms, r.raw, r.score, r.method, r.plate) for r in s.readings],
                )
                if s.icon:
                    db.execute("INSERT INTO templates VALUES(?,?,?,?)", (*key, s.icon))


def finish(db, rid, status, frames):
    with db:
        db.execute("UPDATE recordings SET status=?,frames=? WHERE id=?", (status, frames, rid))


def sources(db):
    return [
        dict(r)
        for r in db.execute("""SELECT r.*,COUNT(m.id) AS games FROM recordings r
        LEFT JOIN matches m ON r.id=m.recording_id GROUP BY r.id ORDER BY r.id""")
    ]


def tag(db, rid, player, team, patch, played):
    with db:
        db.execute(
            "UPDATE recordings SET player=?, team=?, patch=?, played=? WHERE id=?",
            (player, team, patch, played, rid),
        )


def games(db, rid=None, *, player="", team="", patch="", completed_only=False):
    args = []
    where = []
    for field, value in (("id", rid), ("player", player), ("team", team), ("patch", patch)):
        if value:
            where.append("r." + field + "=?")
            args.append(value)
    if completed_only:
        where.append("r.status='done'")
    query = """SELECT m.*,r.player,r.team,r.patch,r.played,r.path,p.side,p.slot,p.unit
        FROM matches m JOIN recordings r ON r.id=m.recording_id
        JOIN picks p ON m.id=p.match_id"""
    if where:
        query += " WHERE " + " AND ".join(where)
    rows = {}
    for item in db.execute(query + " ORDER BY m.id", args):
        mid = item["id"]
        if mid not in rows:
            rows[mid] = dict(item)
            for key in ("side", "slot", "unit"):
                del rows[mid][key]
            rows[mid].update(bans=[None, None], ours=[None] * 5, theirs=[None] * 5)
        s, i = item["side"], item["slot"]
        g = rows[mid]
        name = NAMES.get(item["unit"])
        if i:
            g[("ours", "theirs")[s]][i - 1] = name
        else:
            g["bans"][s] = name
    return list(rows.values())


def ready(row):
    return (row["mode"] == "NO_BAN" or (row["mode"] == "BAN" and all(row["bans"]))) and all(
        row["ours"] + row["theirs"]
    )


def early(row):
    return (
        bool(row["result"])
        and not any(row["ours"] + row["theirs"])
        and (row["end_ms"] - row["start_ms"] < 12000)
    )


def evidence(db, mid):
    best = {}
    for row in db.execute("SELECT * FROM observations WHERE match_id=? ORDER BY score", (mid,)):
        best[row["slot"], row["side"]] = dict(row)
    for slot, side, icon in db.execute(
        "SELECT slot, side, icon FROM templates WHERE match_id=?", (mid,)
    ):
        best.setdefault((slot, side), {"crop": icon})
    return best


def correct(db, mid, mode, bans, ours, theirs, result):
    if (
        mode not in ("NO_BAN", "BAN", "UNKNOWN")
        or len(bans) != 2
        or len(ours) != 5
        or len(theirs) != 5
    ):
        raise ValueError("请检查禁选及五手阵容")
    if result not in ("win", "loss", None):
        raise ValueError("胜负值无效")
    if mode == "NO_BAN":
        bans = [None, None]
    if any(n and n not in ROSTER for n in bans + ours + theirs):
        raise ValueError("请使用名录内的正式名")
    if mode == "BAN" and set(filter(None, bans)).intersection(ours + theirs):
        raise ValueError("上阵式神与禁选冲突")
    with db:
        changed = db.execute("SELECT mode FROM matches WHERE id=?", (mid,)).fetchone()[0] != mode
        db.execute("UPDATE matches SET mode=?,result=?,manual=1 WHERE id=?", (mode, result, mid))
        for side, choices in enumerate((ours, theirs)):
            for i, name in enumerate([bans[side], *choices]):
                key = (mid, i, side)
                change = db.execute(
                    """UPDATE picks SET unit=?,method='manual'
                    WHERE match_id=? AND slot=? AND side=? AND unit IS NOT ?""",
                    (unit(name), *key, unit(name)),
                )
                if change.rowcount:
                    changed = True
                    db.execute("DELETE FROM templates WHERE match_id=? AND slot=? AND side=?", key)
        if changed:
            db.execute("UPDATE studies SET lesson=NULL,model=NULL WHERE match_id=?", (mid,))


def templates(db):
    return list(
        db.execute("""SELECT p.slot,p.side,p.unit,t.icon FROM picks p JOIN templates t
        USING(match_id,slot,side) JOIN matches m ON p.match_id=m.id
        JOIN recordings r ON r.id=m.recording_id
        WHERE r.status='done' AND p.unit IS NOT NULL AND p.method IN ('exact','mapped')
        ORDER BY p.match_id DESC""")
    )


def recheck(db):
    """用当前字典和同侧历史头像补读空位。只读保存的证据，不解码原片。"""
    pending = db.execute("""
        SELECT p.match_id,p.slot,p.side,t.icon FROM picks p
        JOIN matches m ON m.id=p.match_id JOIN recordings r ON r.id=m.recording_id
        LEFT JOIN templates t USING(match_id,slot,side)
        WHERE r.status='done' AND p.method='unknown' AND (p.slot>0 OR m.mode='BAN')
    """).fetchall()
    bank = vision.Portraits(templates(db))
    changes = []
    for mid, slot, side, icon in pending:
        key = mid, slot, side
        item = Slot(icon=icon)
        for word, score, ms in db.execute(
            "SELECT raw,score,ms FROM observations WHERE match_id=? AND slot=? AND side=?", key
        ):
            item.readings.append(vision.Reading(word, score, *vision.resolve(word), b"", ms))
        if icon and not item.choice()[0]:
            item.portrait_name = bank.lookup(side, slot, icon)
        name, method = item.choice()
        if name:
            changes.append((unit(name), method, *key))
    with db:
        db.executemany(
            """UPDATE picks SET unit=?, method=? WHERE match_id=? AND slot=? AND side=?
            AND method='unknown'""",
            changes,
        )
    return len(changes)


def study(db, mid):
    row = db.execute("SELECT * FROM studies WHERE match_id=?", (mid,)).fetchone()
    if row is None:
        return {}
    result = dict(row)
    for key in ("transcript", "opening", "lesson"):
        if result[key] is not None:
            result[key] = json.loads(result[key])
    return result


def save_transcript(db, mid, lines):
    with db:
        db.execute(
            """INSERT INTO studies(match_id,transcript) VALUES(?,?)
            ON CONFLICT(match_id) DO UPDATE SET transcript=excluded.transcript, lesson=NULL, model=NULL""",
            (mid, json.dumps(lines, ensure_ascii=False)),
        )


def save_opening(db, mid, opening, storyboard):
    with db:
        db.execute(
            """INSERT INTO studies(match_id,opening,storyboard) VALUES(?,?,?)
            ON CONFLICT(match_id) DO UPDATE SET opening=excluded.opening,storyboard=excluded.storyboard,
            lesson=NULL, model=NULL""",
            (mid, json.dumps(opening, ensure_ascii=False), storyboard),
        )


def save_lesson(db, mid, lesson, model):
    with db:
        db.execute(
            "UPDATE studies SET lesson=?,model=? WHERE match_id=?",
            (json.dumps(lesson, ensure_ascii=False), model, mid),
        )


def lessons(db):
    return {
        r[0]: json.loads(r[1])
        for r in db.execute("SELECT match_id,lesson FROM studies WHERE lesson IS NOT NULL")
    }
