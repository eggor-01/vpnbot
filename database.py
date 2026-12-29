import sqlite3
from datetime import datetime, date
from dateutil.relativedelta import relativedelta

DB_PATH = "vpn_payments.db"

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS friends (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            tariff TEXT DEFAULT '',
            telegram_chat_id INTEGER,
            monthly_amount REAL NOT NULL DEFAULT 0,
            next_payment_date TEXT NOT NULL,
            reminder_days INTEGER NOT NULL DEFAULT 3,
            note TEXT DEFAULT '',
            reminded_for_date TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            friend_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            paid_at TEXT NOT NULL,
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            note TEXT,
            FOREIGN KEY (friend_id) REFERENCES friends(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        """)
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(friends)")]
        for col, ddl in [
            ("tariff", "ALTER TABLE friends ADD COLUMN tariff TEXT DEFAULT ''"),
            ("reminder_days", "ALTER TABLE friends ADD COLUMN reminder_days INTEGER DEFAULT 3"),
            ("note", "ALTER TABLE friends ADD COLUMN note TEXT DEFAULT ''"),
            ("reminded_for_date", "ALTER TABLE friends ADD COLUMN reminded_for_date TEXT"),
            ("pending_claim", "ALTER TABLE friends ADD COLUMN pending_claim INTEGER DEFAULT 0"),
            ("snooze_until", "ALTER TABLE friends ADD COLUMN snooze_until TEXT"),
            ("paused", "ALTER TABLE friends ADD COLUMN paused INTEGER DEFAULT 0"),
        ]:
            if col not in cols:
                conn.execute(ddl)

def add_friend(name, monthly_amount, next_payment_date, tariff="", reminder_days=3, telegram_chat_id=None, note=""):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO friends (name, tariff, telegram_chat_id, monthly_amount, next_payment_date, reminder_days, note) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (name, tariff, telegram_chat_id, monthly_amount, next_payment_date, reminder_days, note))
        return cur.lastrowid

def update_friend(friend_id, **fields):
    allowed = {"name", "tariff", "monthly_amount", "next_payment_date", "reminder_days",
               "telegram_chat_id", "note", "reminded_for_date", "active",
               "pending_claim", "snooze_until", "paused"}
    sets, vals = [], []
    for k, v in fields.items():
        if k in allowed:
            sets.append(f"{k} = ?")
            vals.append(v)
    if not sets:
        return
    vals.append(friend_id)
    with get_conn() as conn:
        conn.execute(f"UPDATE friends SET {', '.join(sets)} WHERE id = ?", vals)

def delete_friend(friend_id):
    with get_conn() as conn:
        conn.execute("UPDATE friends SET active = 0 WHERE id = ?", (friend_id,))

def get_friend(friend_id):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM friends WHERE id = ?", (friend_id,)).fetchone()
        return dict(r) if r else None

def get_friend_by_chat_id(chat_id):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM friends WHERE telegram_chat_id = ? AND active = 1", (chat_id,)).fetchone()
        return dict(r) if r else None

def mark_paid(friend_id, amount=None):
    with get_conn() as conn:
        f = conn.execute("SELECT * FROM friends WHERE id = ?", (friend_id,)).fetchone()
        if not f:
            raise ValueError("Друг не найден")
        pay_amount = amount if amount is not None else f["monthly_amount"]
        ps = date.fromisoformat(f["next_payment_date"])
        pe = ps + relativedelta(months=1)
        conn.execute(
            "INSERT INTO payments (friend_id, amount, paid_at, period_start, period_end) VALUES (?, ?, ?, ?, ?)",
            (friend_id, pay_amount, datetime.now().isoformat(), ps.isoformat(), pe.isoformat()))
        conn.execute(
            "UPDATE friends SET next_payment_date = ?, reminded_for_date = NULL, pending_claim = 0, snooze_until = NULL WHERE id = ?",
            (pe.isoformat(), friend_id))
        return dict(f)

def list_friends(include_paused=True):
    with get_conn() as conn:
        if include_paused:
            rows = conn.execute("SELECT * FROM friends WHERE active = 1 ORDER BY next_payment_date").fetchall()
        else:
            rows = conn.execute("SELECT * FROM friends WHERE active = 1 AND paused = 0 ORDER BY next_payment_date").fetchall()
        return [dict(r) for r in rows]

def get_history(friend_id=None, limit=20):
    with get_conn() as conn:
        if friend_id:
            rows = conn.execute(
                "SELECT p.*, f.name FROM payments p JOIN friends f ON f.id = p.friend_id WHERE p.friend_id = ? ORDER BY p.paid_at DESC LIMIT ?",
                (friend_id, limit)).fetchall()
        else:
            rows = conn.execute(
                "SELECT p.*, f.name FROM payments p JOIN friends f ON f.id = p.friend_id ORDER BY p.paid_at DESC LIMIT ?",
                (limit,)).fetchall()
        return [dict(r) for r in rows]

def get_owner():
    with get_conn() as conn:
        r = conn.execute("SELECT value FROM settings WHERE key = 'owner'").fetchone()
        return int(r["value"]) if r else None

def set_owner(chat_id):
    with get_conn() as conn:
        conn.execute("INSERT INTO settings (key, value) VALUES ('owner', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (str(chat_id),))

def get_setting(key, default=None):
    with get_conn() as conn:
        r = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return r["value"] if r else default

def set_setting(key, value):
    with get_conn() as conn:
        conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, str(value)))
