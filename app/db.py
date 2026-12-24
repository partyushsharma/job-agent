import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY, source TEXT NOT NULL, external_id TEXT NOT NULL,
  title TEXT NOT NULL, company TEXT NOT NULL, location TEXT NOT NULL DEFAULT '',
  remote INTEGER NOT NULL DEFAULT 0, url TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
  posted_at TEXT, found_at TEXT NOT NULL, skills TEXT NOT NULL DEFAULT '[]',
  hidden_contact INTEGER NOT NULL DEFAULT 0,
  score INTEGER NOT NULL DEFAULT 0, reasons TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'new', UNIQUE(source, external_id));
CREATE INDEX IF NOT EXISTS jobs_score ON jobs(status, score DESC);
CREATE TABLE IF NOT EXISTS contacts (
  id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, value TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
  context TEXT NOT NULL DEFAULT '', found_at TEXT NOT NULL, UNIQUE(job_id, kind, value));
CREATE TABLE IF NOT EXISTS drafts (
  id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id),
  kind TEXT NOT NULL DEFAULT 'first', to_email TEXT NOT NULL, subject TEXT NOT NULL,
  body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft', error TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL, sent_at TEXT, thread_id TEXT, message_id TEXT,
  replied INTEGER NOT NULL DEFAULT 0);  -- plus approved_at, auto and why, added in init()
-- One first email and one follow-up per address, whatever the job.
CREATE UNIQUE INDEX IF NOT EXISTS one_live_email ON drafts(lower(to_email), kind)
  WHERE status != 'discarded';
CREATE TABLE IF NOT EXISTS suppressed (email TEXT PRIMARY KEY, added_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS applications (
  job_id INTEGER PRIMARY KEY REFERENCES jobs(id), stage TEXT NOT NULL DEFAULT 'applied',
  channel TEXT NOT NULL DEFAULT '', applied_at TEXT NOT NULL, follow_up_on TEXT, notes TEXT NOT NULL DEFAULT '',
  did_apply INTEGER NOT NULL DEFAULT 0);  -- 0: only wrote to someone so far, so messages must not say "I applied"
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id), at TEXT NOT NULL, text TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_job ON events(job_id, id);
-- LinkedIn messages the person says they sent. One per recruiter, like email.
CREATE TABLE IF NOT EXISTS outreach (
  id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id), person TEXT NOT NULL,
  profile_url TEXT NOT NULL UNIQUE, kind TEXT NOT NULL, sent_at TEXT NOT NULL);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect():
    config.DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    con = sqlite3.connect(config.DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def init():
    config.DATA.mkdir(parents=True, exist_ok=True)
    config.DATA.chmod(0o700)                       # resume, contacts and sign-in: this user only
    config.DB_PATH.touch(mode=0o600)
    config.DB_PATH.chmod(0o600)                    # also holds the phone's key
    with connect() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        if "approved_at" not in {r["name"] for r in con.execute("PRAGMA table_info(drafts)")}:
            con.execute("ALTER TABLE drafts ADD COLUMN approved_at TEXT")      # set when you schedule an email
        if "auto" not in {r["name"] for r in con.execute("PRAGMA table_info(drafts)")}:
            con.execute("ALTER TABLE drafts ADD COLUMN auto INTEGER NOT NULL DEFAULT 0")    # points, when the app picked it; 0 when you did
            con.execute("ALTER TABLE drafts ADD COLUMN why TEXT NOT NULL DEFAULT ''")
        # A crash mid-send leaves the outcome unknown. Never retry those silently.
        con.execute("UPDATE drafts SET status='unknown', error='The app stopped while sending. "
                    "Check your Gmail Sent folder.' WHERE status='sending'")
        # Jobs marked applied before the tracker existed
        con.execute("INSERT OR IGNORE INTO applications(job_id,stage,channel,applied_at,did_apply) "
                    "SELECT j.id,'applied','',coalesce((SELECT max(sent_at) FROM drafts d WHERE d.job_id=j.id),j.found_at), "
                    "NOT EXISTS(SELECT 1 FROM drafts d WHERE d.job_id=j.id AND d.status IN ('sent','unknown')) FROM jobs j WHERE j.status='applied'")


def wipe():
    """Empties every table and overwrites the freed space, so deleted text can't be read back from the file."""
    with connect() as con:
        con.execute("PRAGMA secure_delete=ON")
        for t in ("contacts", "drafts", "applications", "events", "outreach", "suppressed", "jobs", "kv"):
            con.execute(f"DELETE FROM {t}")
    con = sqlite3.connect(config.DB_PATH, timeout=15, isolation_level=None)
    try:
        con.execute("PRAGMA secure_delete=ON")
        con.execute("VACUUM")
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        con.close()


def get(key, default=None):
    with connect() as con:
        row = con.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def put(key, value):
    with connect() as con:
        con.execute("INSERT INTO kv VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, json.dumps(value)))


def prefs() -> dict:
    return {**config.DEFAULT_PREFS, **(get("prefs") or {})}
