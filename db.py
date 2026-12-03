"""Small SQLite data layer. All SQL statements are parameterized."""
import random
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from flask import current_app, g
from utils import ALPHABET, ID_OFFSET, base62_encode

SCHEMA = """
CREATE TABLE IF NOT EXISTS urls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE,
    original_url TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT,
    click_count INTEGER NOT NULL DEFAULT 0 CHECK (click_count >= 0)
);
CREATE TABLE IF NOT EXISTS clicks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url_id INTEGER NOT NULL REFERENCES urls(id) ON DELETE CASCADE,
    clicked_at TEXT NOT NULL,
    referrer TEXT,
    user_agent TEXT
);
CREATE INDEX IF NOT EXISTS idx_clicks_url_id ON clicks(url_id);
CREATE INDEX IF NOT EXISTS idx_clicks_clicked_at ON clicks(clicked_at);
"""

def utcnow_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def get_db():
    if "db" not in g:
        db_path = current_app.config["DATABASE"]
        if db_path != ":memory:":
            Path(db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(db_path, timeout=10)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA busy_timeout = 10000")
    return g.db

def close_db(_exc=None):
    if (conn := g.pop("db", None)) is not None:
        conn.close()

def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        conn = get_db()
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        conn.commit()

def create_url(original_url, alias=None, expires_at=None):
    conn = get_db()
    now = utcnow_iso()
    if alias:
        try:
            conn.execute(
                "INSERT INTO urls (code, original_url, created_at, expires_at) VALUES (?,?,?,?)",
                (alias, original_url, now, expires_at),
            )
            conn.commit()
            return alias
        except sqlite3.IntegrityError:
            conn.rollback()
            return None

    cursor = conn.execute(
        "INSERT INTO urls (code, original_url, created_at, expires_at) VALUES (NULL,?,?,?)",
        (original_url, now, expires_at),
    )
    row_id = cursor.lastrowid
    base_code = base62_encode(row_id + ID_OFFSET)
    code = base_code
    while True:
        try:
            conn.execute("UPDATE urls SET code = ? WHERE id = ?", (code, row_id))
            conn.commit()
            return code
        except sqlite3.IntegrityError:
            code = base_code + random.choice(ALPHABET)

def get_url(code):
    return get_db().execute("SELECT * FROM urls WHERE code = ?", (code,)).fetchone()

def record_click(url_id, referrer, user_agent):
    conn = get_db()
    conn.execute(
        "INSERT INTO clicks (url_id, clicked_at, referrer, user_agent) VALUES (?,?,?,?)",
        (url_id, utcnow_iso(), (referrer or "")[:255], (user_agent or "")[:300]),
    )
    conn.execute("UPDATE urls SET click_count = click_count + 1 WHERE id = ?", (url_id,))
    conn.commit()

def get_stats(code):
    conn = get_db()
    if not (row := get_url(code)):
        return None
    by_day = conn.execute(
        "SELECT substr(clicked_at, 1, 10) AS day, COUNT(*) AS clicks "
        "FROM clicks WHERE url_id = ? GROUP BY day ORDER BY day DESC LIMIT 30",
        (row["id"],),
    ).fetchall()
    referrers = conn.execute(
        "SELECT COALESCE(NULLIF(referrer, ''), 'direct') AS referrer_name, COUNT(*) AS clicks "
        "FROM clicks WHERE url_id = ? GROUP BY referrer_name ORDER BY clicks DESC LIMIT 5",
        (row["id"],),
    ).fetchall()
    return {
        "code": row["code"],
        "original_url": row["original_url"],
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "total_clicks": row["click_count"],
        "clicks_by_day": [dict(item) for item in by_day],
        "top_referrers": [{"referrer": r["referrer_name"], "clicks": r["clicks"]} for r in referrers],
    }