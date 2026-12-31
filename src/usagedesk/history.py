"""Local, per-connection measurements. No login data, account names or raw API responses."""

import sqlite3
import time
from contextlib import closing, contextmanager
from uuid import uuid4


class History:
    def __init__(self, folder):
        self.file = folder / "usage-history.sqlite3"

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.file, timeout=0.2)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("""CREATE TABLE IF NOT EXISTS samples (
                uid TEXT, provider TEXT, pool TEXT, quota TEXT, window INTEGER,
                stamp REAL, used REAL, reset REAL, archived INTEGER DEFAULT 0,
                PRIMARY KEY(uid,pool,quota,window,stamp)) WITHOUT ROWID""")
            db.execute(
                "CREATE TABLE IF NOT EXISTS identities(uid TEXT PRIMARY KEY, fingerprint BLOB)"
            )
            yield db

    def record(self, a, snapshot):
        stamp = snapshot.fetched_at.timestamp()
        rows = [
            (
                a.uid,
                a.provider,
                snapshot.quota_groups.get(q.key, "account"),
                q.key,
                q.window_seconds or 0,
                stamp,
                q.used_percent,
                q.reset_at_utc.timestamp() if q.reset_at_utc else None,
            )
            for q in snapshot.limits
            if q.used_percent is not None
        ]
        if rows:
            with self.db() as db:
                if snapshot.identity:
                    import hashlib

                    fingerprint = hashlib.sha256(snapshot.identity.encode()).digest()
                    old = db.execute(
                        "SELECT fingerprint FROM identities WHERE uid=?", (a.uid,)
                    ).fetchone()
                    if old and old[0] != fingerprint:
                        db.execute(
                            "UPDATE samples SET uid=?, archived=1 WHERE uid=?", (uuid4().hex, a.uid)
                        )
                    db.execute(
                        "INSERT OR REPLACE INTO identities VALUES(?,?)", (a.uid, fingerprint)
                    )
                db.executemany("INSERT OR IGNORE INTO samples VALUES(?,?,?,?,?,?,?,?,0)", rows)
                db.execute(
                    "DELETE FROM samples WHERE uid=? AND stamp<? AND archived=0",
                    (a.uid, stamp - 35 * 86400),
                )

    def detach(self, uid, delete=False):
        if not self.file.exists():
            return
        with self.db() as db:
            db.execute("DELETE FROM identities WHERE uid=?", (uid,))
            if delete:
                db.execute("DELETE FROM samples WHERE uid=?", (uid,))
            else:
                db.execute("UPDATE samples SET uid=?, archived=1 WHERE uid=?", (uuid4().hex, uid))

    def keys(self, archives=False):
        if not self.file.exists():
            return []
        with self.db() as db:
            return db.execute(
                """SELECT DISTINCT uid,provider,pool,quota,window,archived
                               FROM samples WHERE archived<=? ORDER BY provider,uid,window""",
                (archives,),
            ).fetchall()

    def read(self, key, days=0):
        uid, _, pool, quota, window, archived = key
        with self.db() as db:
            rows = db.execute(
                """SELECT stamp,used,reset FROM samples
                WHERE uid=? AND pool=? AND quota=? AND window=? ORDER BY stamp""",
                (uid, pool, quota, window),
            ).fetchall()
        if not rows:
            return []
        if days:
            end = rows[-1][0] if archived else time.time()
            return [r for r in rows if r[0] >= end - days * 86400]
        return cycle(rows)


def cycle(rows):
    start = len(rows) - 1
    while (
        start > 0 and rows[start - 1][2] == rows[start][2] and rows[start - 1][1] <= rows[start][1]
    ):
        start -= 1
    return rows[start:]


def personal(rows):
    # Walk forward, scoring each hourly interval before learning from it.
    from datetime import datetime

    bins = {}
    errors = []
    if not rows:
        return None, None, 0
    start = rows[0]
    for row in rows[1:]:
        seconds = row[0] - start[0]
        if start[2] != row[2] or row[1] < start[1] or seconds > 4500:
            start = row
            continue
        if seconds < 3600:
            continue
        hour = datetime.fromtimestamp(start[0]).hour
        values = bins.setdefault(hour, [])
        rate = (row[1] - start[1]) * 3600 / seconds
        if len(values) >= 3:
            errors.append(abs(sum(values) / len(values) - rate))
        values.append(rate)
        start = row
    sample = bins.get(datetime.fromtimestamp(rows[-1][0]).hour, [])
    return (
        sum(sample) / len(sample) if len(sample) >= 3 else None,
        sum(errors) / len(errors) if errors else None,
        len(errors),
    )


def pace(rows, minutes):
    if len(rows) < 2:
        return None
    end = rows[-1][0]
    start = end - minutes * 60
    a = min(rows, key=lambda r: abs(r[0] - start))
    if abs(a[0] - start) > minutes * 18 or a[0] >= end:
        return None
    return (rows[-1][1] - a[1]) * 3600 / (end - a[0])


def projection(rows, rate):
    t, u, r = rows[-1]
    if not r or r <= t:
        return None, None, None
    left = max(0, 100 - u)
    hours = (r - t) / 3600
    return (
        left / hours,
        None if rate is None else max(0, left - rate * hours),
        t + left * 3600 / rate if rate and rate * hours >= left else None,
    )
