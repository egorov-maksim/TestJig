"""SQLite storage. Test history is append-only: nothing here deletes a test."""
import json
import sqlite3
from datetime import datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS tests (
    id INTEGER PRIMARY KEY,
    source_ip TEXT NOT NULL,
    source_file TEXT,
    serial_no TEXT NOT NULL,
    test_timestamp TEXT NOT NULL,
    product TEXT,
    firmware_version TEXT,
    mac_address TEXT,
    lqi INTEGER,
    communication_approved INTEGER,
    calibration_approved INTEGER,
    power_approved INTEGER,
    environmental_approved INTEGER,
    battery_capacity INTEGER,
    battery_voltage REAL,
    charge_current REAL,
    current_draw REAL,
    return_voltage REAL,
    humidity INTEGER,
    temperature REAL,
    fields_json TEXT,   -- every column of the source record, in file order
    raw_header TEXT,    -- header line of the source file
    raw_record TEXT,    -- the original line, untouched
    created_at TEXT NOT NULL,
    -- Prevents re-importing the same record. Filename is deliberately NOT part
    -- of the key: both jigs write identically named files.
    UNIQUE (source_ip, serial_no, test_timestamp)
);
CREATE INDEX IF NOT EXISTS idx_tests_serial ON tests (serial_no);
CREATE INDEX IF NOT EXISTS idx_tests_time ON tests (test_timestamp DESC);

CREATE TABLE IF NOT EXISTS sync_files (
    source_ip TEXT NOT NULL,
    filename TEXT NOT NULL,
    size INTEGER,
    mtime REAL,
    PRIMARY KEY (source_ip, filename)
);

CREATE TABLE IF NOT EXISTS sync_status (
    source_ip TEXT PRIMARY KEY,
    last_attempt TEXT,
    last_success TEXT,
    last_error TEXT,
    last_new_records INTEGER
);
"""

COLUMNS = [
    "source_ip", "source_file", "serial_no", "test_timestamp", "product",
    "firmware_version", "mac_address", "lqi", "communication_approved",
    "calibration_approved", "power_approved", "environmental_approved",
    "battery_capacity", "battery_voltage", "charge_current", "current_draw",
    "return_voltage", "humidity", "temperature", "fields_json", "raw_header",
    "raw_record",
]


def now():
    return datetime.now().isoformat(timespec="seconds")


def connect(path):
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db(path):
    conn = connect(path)
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def insert_test(conn, rec):
    """Insert one record. Returns True if new, False if already imported."""
    values = [rec.get(c) for c in COLUMNS]
    cur = conn.execute(
        f"INSERT OR IGNORE INTO tests ({', '.join(COLUMNS)}, created_at) "
        f"VALUES ({', '.join('?' * len(COLUMNS))}, ?)",
        values + [now()],
    )
    return cur.rowcount == 1


def _like(q):
    q = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{q}%"


# Every query that returns tests also returns ``prev_mac``: the MAC of the most recent
# earlier test of the same serial, on any jig (NULL for the first test, blank MACs
# ignored). It drives the "MAC changed" warning.
_SELECT = """
SELECT t.*, (
    SELECT p.mac_address FROM tests p
    WHERE p.serial_no = t.serial_no
      AND p.mac_address IS NOT NULL AND p.mac_address <> ''
      AND (p.test_timestamp < t.test_timestamp
           OR (p.test_timestamp = t.test_timestamp AND p.id < t.id))
    ORDER BY p.test_timestamp DESC, p.id DESC LIMIT 1
) AS prev_mac
FROM tests t
"""


def list_tests(conn, q="", limit=100, offset=0):
    """Newest first. ``q`` matches any part of the serial, case-insensitive."""
    where, args = "", []
    if q.strip():
        where, args = "WHERE t.serial_no LIKE ? ESCAPE '\\' COLLATE NOCASE", [_like(q)]
    rows = conn.execute(
        f"{_SELECT} {where} ORDER BY t.test_timestamp DESC, t.id DESC LIMIT ? OFFSET ?",
        args + [limit + 1, offset],
    ).fetchall()
    return rows[:limit], len(rows) > limit


def latest_id(conn):
    """Highest test id (0 when empty): changes whenever a new test is imported."""
    return conn.execute("SELECT COALESCE(MAX(id), 0) FROM tests").fetchone()[0]


def tests_for_serials(conn, serials):
    """All tests of the given serials, oldest first: ``{serial: [row, ...]}`` (unknown serials absent)."""
    found = {}
    serials = list(dict.fromkeys(serials))
    for i in range(0, len(serials), 500):  # stay under SQLite's variable limit
        chunk = serials[i:i + 500]
        rows = conn.execute(
            f"SELECT * FROM tests WHERE serial_no IN ({','.join('?' * len(chunk))}) "
            "ORDER BY test_timestamp, id", chunk)
        for row in rows:
            found.setdefault(row["serial_no"], []).append(row)
    return found


def all_test_stubs(conn):
    """Just id, serial and timestamp of every test (for the repeat-wings summary)."""
    return conn.execute("SELECT id, serial_no, test_timestamp FROM tests").fetchall()


def tests_by_ids(conn, ids):
    """``{id: row}`` for the given test ids."""
    found = {}
    ids = list(dict.fromkeys(ids))
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        for row in conn.execute(f"SELECT * FROM tests WHERE id IN ({','.join('?' * len(chunk))})", chunk):
            found[row["id"]] = row
    return found


def get_test(conn, test_id):
    return conn.execute(f"{_SELECT} WHERE t.id = ?", (test_id,)).fetchone()


def history(conn, serial_no):
    return conn.execute(
        f"{_SELECT} WHERE t.serial_no = ? ORDER BY t.test_timestamp DESC, t.id DESC",
        (serial_no,),
    ).fetchall()


def fields(row):
    """The record's columns as [(name, value), ...] in file order."""
    return [tuple(p) for p in json.loads(row["fields_json"] or "[]")]


def get_file_state(conn, source_ip, filename):
    return conn.execute(
        "SELECT size, mtime FROM sync_files WHERE source_ip = ? AND filename = ?",
        (source_ip, filename),
    ).fetchone()


def set_file_state(conn, source_ip, filename, size, mtime):
    conn.execute(
        "INSERT OR REPLACE INTO sync_files (source_ip, filename, size, mtime) VALUES (?,?,?,?)",
        (source_ip, filename, size, mtime),
    )


def set_sync_status(conn, source_ip, error=None, new_records=0):
    ts = now()
    conn.execute(
        "INSERT OR IGNORE INTO sync_status (source_ip) VALUES (?)", (source_ip,)
    )
    if error is None:
        conn.execute(
            "UPDATE sync_status SET last_attempt=?, last_success=?, last_error=NULL, "
            "last_new_records=? WHERE source_ip=?",
            (ts, ts, new_records, source_ip),
        )
    else:
        conn.execute(
            "UPDATE sync_status SET last_attempt=?, last_error=? WHERE source_ip=?",
            (ts, error, source_ip),
        )
    conn.commit()


def get_sync_status(conn):
    return {r["source_ip"]: r for r in conn.execute("SELECT * FROM sync_status")}
