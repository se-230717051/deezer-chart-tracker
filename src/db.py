"""Shared database helpers. Every script connects through connect()."""
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("DB_PATH") or ROOT / "data" / "deezer.db")
SCHEMA_PATH = ROOT / "sql" / "schema.sql"
LOG_DB_PATH = Path(os.environ.get("PIPELINE_LOG_DB") or ROOT / "data" / "pipeline_log.db")
LOCK_PATH = Path(os.environ.get("PIPELINE_LOCK") or ROOT / "data" / "pipeline.lock")
RUN_TIME_FORMAT = "%Y-%m-%dT%H:%MZ"

# One fixed query per table (used to count rows and compare contents).
TABLE_QUERIES = {
    "genre": "SELECT * FROM genre",
    "artist": "SELECT * FROM artist",
    "album": "SELECT * FROM album",
    "track": "SELECT * FROM track",
    "recording": "SELECT * FROM recording",
    "track_detail": "SELECT * FROM track_detail",
    "album_detail": "SELECT * FROM album_detail",
    "chart_entry": "SELECT * FROM chart_entry",
    "artist_fans": "SELECT * FROM artist_fans",
    "track_recording": "SELECT * FROM track_recording",
    "quarantine": "SELECT * FROM quarantine",
}


def connect(path=None, create=False):
    """Open the database and switch foreign key checking ON (it is OFF by default).

    A database that should already exist is NOT created silently: a wrong path would give an
    empty database and every later step would 'succeed' on nothing. Only load.py (which builds
    the database) and the run log pass create=True.
    """
    target = Path(path or DB_PATH)
    if not create and not target.exists():
        raise SystemExit("Database %s does not exist. Run python src/load.py first." % target)
    con = sqlite3.connect(target)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def connect_ro(path=None):
    """Open a database READ-ONLY: a write raises an error. Used by monitor.py and the notebook."""
    target = Path(path or DB_PATH).resolve()
    if not target.exists():
        raise FileNotFoundError("Database %s does not exist" % target)
    return sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)


# ---------- the pipeline's clock ----------

def parse_run_time(text=None):
    """'2026-11-20T08:10Z' -> aware UTC datetime. No text = now (the only default clock)."""
    if text is None:
        return datetime.now(timezone.utc).replace(second=0, microsecond=0)
    for form in (RUN_TIME_FORMAT, "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, form).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    raise ValueError("run time must look like 2026-11-20T08:10Z, got %r" % text)


def format_run_time(moment):
    return moment.astimezone(timezone.utc).strftime(RUN_TIME_FORMAT)


def create_schema(con):
    if sqlite3.sqlite_version_info < (3, 37, 0):
        raise SystemExit("SQLite %s is too old: STRICT tables need 3.37 or newer. "
                         "Install a newer Python." % sqlite3.sqlite_version)
    con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def snapshot(con):
    """Return {table: sorted rows} for every table."""
    return {table: sorted(con.execute(query).fetchall(), key=repr)
            for table, query in TABLE_QUERIES.items()}


def row_counts(con):
    return {table: len(rows) for table, rows in snapshot(con).items()}
