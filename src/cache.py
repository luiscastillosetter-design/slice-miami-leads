"""Checkpoint/caché SQLite: permite pausar y reanudar sin repetir trabajo."""
import json, sqlite3, time
from .config import DB_PATH


def _conn():
    c = sqlite3.connect(DB_PATH)
    c.execute("""CREATE TABLE IF NOT EXISTS results(
        phase TEXT, name TEXT, data TEXT, ts REAL, PRIMARY KEY(phase, name))""")
    return c


def get(phase, name):
    with _conn() as c:
        r = c.execute("SELECT data FROM results WHERE phase=? AND name=?", (phase, name)).fetchone()
    return json.loads(r[0]) if r else None


def put(phase, name, data):
    with _conn() as c:
        c.execute("INSERT OR REPLACE INTO results VALUES(?,?,?,?)",
                  (phase, name, json.dumps(data, ensure_ascii=False), time.time()))


def all_(phase):
    with _conn() as c:
        rows = c.execute("SELECT name, data FROM results WHERE phase=?", (phase,)).fetchall()
    return {n: json.loads(d) for n, d in rows}
