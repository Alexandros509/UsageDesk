"""Local, per-connection measurements. No login data, account names or raw API responses."""
import sqlite3
import time
from contextlib import closing, contextmanager
from uuid import uuid4


class History:
    def __init__(self, folder):
        self.file = folder / 'usage-history.sqlite3'

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.file, timeout=0.2)) as db, db:
            db.execute('PRAGMA secure_delete=ON')
            db.execute("""CREATE TABLE IF NOT EXISTS samples (
                uid TEXT, provider TEXT, pool TEXT, quota TEXT, window INTEGER,
                stamp REAL, used REAL, reset REAL, archived INTEGER DEFAULT 0,
                PRIMARY KEY(uid,pool,quota,window,stamp)) WITHOUT ROWID""")
            yield db

    def record(self, a, snapshot):
        stamp = snapshot.fetched_at.timestamp()
        rows = [(a.uid,a.provider,snapshot.quota_groups.get(q.key,'account'),q.key,
                 q.window_seconds or 0,stamp,q.used_percent,
                 q.reset_at_utc.timestamp() if q.reset_at_utc else None)
                for q in snapshot.limits if q.used_percent is not None]
        if rows:
            with self.db() as db:
                db.executemany('INSERT OR IGNORE INTO samples VALUES(?,?,?,?,?,?,?,?,0)',rows)
                db.execute('DELETE FROM samples WHERE uid=? AND stamp<? AND archived=0',
                           (a.uid,stamp-35*86400))

    def detach(self, uid, delete=False):
        if not self.file.exists():
            return
        with self.db() as db:
            if delete:
                db.execute('DELETE FROM samples WHERE uid=?',(uid,))
            else:
                db.execute('UPDATE samples SET uid=?, archived=1 WHERE uid=?',(uuid4().hex,uid))

    def keys(self, archives=False):
        if not self.file.exists():
            return []
        with self.db() as db:
            return db.execute("""SELECT DISTINCT uid,provider,pool,quota,window,archived
                               FROM samples WHERE archived<=? ORDER BY provider,uid,window""",(archives,)).fetchall()

    def read(self, key, days=0):
        uid,_,pool,quota,window,archived = key
        with self.db() as db:
            rows = db.execute("""SELECT stamp,used,reset FROM samples
                WHERE uid=? AND pool=? AND quota=? AND window=? ORDER BY stamp""",
                (uid,pool,quota,window)).fetchall()
        if not rows:
            return []
        if days:
            end = rows[-1][0] if archived else time.time()
            return [r for r in rows if r[0]>=end-days*86400]
        return cycle(rows)


def cycle(rows):
    start = len(rows)-1
    while start>0 and rows[start-1][2] == rows[start][2] and rows[start-1][1] <= rows[start][1]:
        start -= 1
    return rows[start:]
