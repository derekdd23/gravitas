"""SQLite storage. One file, gravitas.db in the data folder."""

import json
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    ts REAL PRIMARY KEY,
    lat REAL, lon REAL, elev REAL, speed REAL, batt_kw REAL,
    soc REAL, kwh REAL, odo REAL, charge_kw REAL, outside REAL,
    power TEXT, trip_id INTEGER, charge_id INTEGER
);
CREATE INDEX IF NOT EXISTS samples_trip ON samples(trip_id);
CREATE INDEX IF NOT EXISTS samples_charge ON samples(charge_id);

CREATE TABLE IF NOT EXISTS trips (
    id INTEGER PRIMARY KEY,
    start_ts REAL, end_ts REAL,
    start_odo REAL, end_odo REAL,
    start_kwh REAL, end_kwh REAL,
    start_soc REAL, end_soc REAL,
    start_lat REAL, start_lon REAL, end_lat REAL, end_lon REAL,
    start_place TEXT, end_place TEXT,
    max_speed REAL, peak_kw REAL, regen_kw REAL,
    outside REAL, modes TEXT, cost REAL
);
CREATE INDEX IF NOT EXISTS trips_start ON trips(start_ts);

CREATE TABLE IF NOT EXISTS charges (
    id INTEGER PRIMARY KEY,
    start_ts REAL, end_ts REAL,
    start_soc REAL, end_soc REAL, limit_pct REAL,
    start_kwh REAL, end_kwh REAL,
    added_kwh REAL, max_kw REAL, amps INTEGER,
    energy_type TEXT, at_home INTEGER,
    lat REAL, lon REAL, place TEXT,
    cost REAL, cost_manual REAL, rate_note TEXT,
    end_reason TEXT, last_session_kwh REAL, odo REAL
);
CREATE INDEX IF NOT EXISTS charges_start ON charges(start_ts);

CREATE TABLE IF NOT EXISTS daily (
    day TEXT PRIMARY KEY,
    health REAL, cap_kwh REAL, odo REAL,
    learned_whmi REAL, rated_whmi REAL,
    fl REAL, fr REAL, rl REAL, rr REAL,
    cell_min REAL, cell_max REAL, outside_min REAL, outside_max REAL,
    sw TEXT
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY,
    ts REAL, key TEXT, title TEXT, body TEXT, level TEXT, sent INTEGER, error TEXT
);

CREATE TABLE IF NOT EXISTS places (
    id INTEGER PRIMARY KEY, name TEXT, lat REAL, lon REAL, radius REAL
);

CREATE TABLE IF NOT EXISTS geocache (
    key TEXT PRIMARY KEY, name TEXT, ts REAL
);

CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY, value TEXT
);
"""


class DB:
    def __init__(self, path):
        self.conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)

    # ------------------------------------------------------------ basics
    def q(self, sql, *args):
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql, *args):
        row = self.conn.execute(sql, args).fetchone()
        return dict(row) if row else None

    def run(self, sql, *args):
        cur = self.conn.execute(sql, args)
        return cur.lastrowid

    def insert(self, table, row):
        cols = list(row)
        sql = f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})"
        return self.run(sql, *[row[c] for c in cols])

    def update(self, table, row_id, changes):
        if not changes:
            return
        sets = ",".join(f"{c}=?" for c in changes)
        self.run(f"UPDATE {table} SET {sets} WHERE id=?", *changes.values(), row_id)

    # ------------------------------------------------------------ key/value
    def get(self, key, default=None):
        row = self.conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row[0])
        except ValueError:
            return default

    def put(self, key, value):
        self.run("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 key, json.dumps(value))

    # ------------------------------------------------------------ samples
    def add_sample(self, s, trip_id=None, charge_id=None):
        self.run("""INSERT OR REPLACE INTO samples
            (ts,lat,lon,elev,speed,batt_kw,soc,kwh,odo,charge_kw,outside,power,trip_id,charge_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 s["ts"], s["lat"], s["lon"], s["elev_m"], s["speed"], s["batt_kw"], s["soc"], s["kwh"],
                 s["odo"], s["charge_kw"] if s["charge_state"] == "charging" else None, s["outside_c"],
                 s["power"], trip_id, charge_id)

    def upsert_day(self, day, s):
        old = self.one("SELECT * FROM daily WHERE day=?", day) or {}
        out_min = min(x for x in (old.get("outside_min"), s["outside_c"]) if x is not None) \
            if (old.get("outside_min") is not None or s["outside_c"] is not None) else None
        out_max = max(x for x in (old.get("outside_max"), s["outside_c"]) if x is not None) \
            if (old.get("outside_max") is not None or s["outside_c"] is not None) else None
        t = s["tires"]
        self.run("""INSERT OR REPLACE INTO daily
            (day,health,cap_kwh,odo,learned_whmi,rated_whmi,fl,fr,rl,rr,cell_min,cell_max,outside_min,outside_max,sw)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                 day, s["health"] or old.get("health"), s["cap_kwh"] or old.get("cap_kwh"), s["odo"],
                 s["learned_whmi"] or old.get("learned_whmi"), s["rated_whmi"] or old.get("rated_whmi"),
                 t["fl"] or old.get("fl"), t["fr"] or old.get("fr"), t["rl"] or old.get("rl"), t["rr"] or old.get("rr"),
                 s["cell_min"], s["cell_max"], out_min, out_max, s["sw"] or old.get("sw"))

    def prune(self, keep_days=730):
        """Keep the detailed samples for two years; trips, charges and daily rows stay forever."""
        self.run("DELETE FROM samples WHERE ts < ? AND trip_id IS NULL AND charge_id IS NULL",
                 time.time() - keep_days * 86400)
