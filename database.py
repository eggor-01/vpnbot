import sqlite3
from contextlib import contextmanager
from datetime import datetime, date
from dateutil.relativedelta import relativedelta

DB_PATH = "vpn_payments.db"

@contextmanager
def db_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db():
    with db_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS friends (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            tariff TEXT DEFAULT '',
            telegram_chat_id INTEGER,
            username TEXT DEFAULT '',
            monthly_amount REAL NOT NULL DEFAULT 0,
            cycle_months INTEGER NOT NULL DEFAULT 1,
            cycle_days INTEGER NOT NULL DEFAULT 0,
            next_payment_date TEXT NOT NULL,
            reminder_days INTEGER NOT NULL DEFAULT 3,
            note TEXT DEFAULT '',
            reminded_for_date TEXT,
            snooze_until TEXT,
            pending_claim INTEGER NOT NULL DEFAULT 0,
            paused INTEGER NOT NULL DEFAULT 0,
            paused_reason TEXT DEFAULT '',
            notify_enabled INTEGER NOT NULL DEFAULT 1,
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
            method TEXT DEFAULT '',
            note TEXT DEFAULT '',
            file_id TEXT,
            FOREIGN KEY (friend_id) REFERENCES friends(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS claims (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            friend_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            comment TEXT DEFAULT '',
            file_id TEXT,
            file_type TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            resolved_at TEXT,
            resolution_note TEXT DEFAULT '',
            FOREIGN KEY (friend_id) REFERENCES friends(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        CREATE TABLE IF NOT EXISTS activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            text TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """)
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(friends)")]
        for col, ddl in [
            ("tariff", "ALTER TABLE friends ADD COLUMN tariff TEXT DEFAULT ''"),
            ("username", "ALTER TABLE friends ADD COLUMN username TEXT DEFAULT ''"),
            ("cycle_months", "ALTER TABLE friends ADD COLUMN cycle_months INTEGER DEFAULT 1"),
            ("cycle_days", "ALTER TABLE friends ADD COLUMN cycle_days INTEGER DEFAULT 0"),
            ("reminder_days", "ALTER TABLE friends ADD COLUMN reminder_days INTEGER DEFAULT 3"),
            ("note", "ALTER TABLE friends ADD COLUMN note TEXT DEFAULT ''"),
            ("reminded_for_date", "ALTER TABLE friends ADD COLUMN reminded_for_date TEXT"),
            ("snooze_until", "ALTER TABLE friends ADD COLUMN snooze_until TEXT"),
            ("pending_claim", "ALTER TABLE friends ADD COLUMN pending_claim INTEGER DEFAULT 0"),
            ("paused", "ALTER TABLE friends ADD COLUMN paused INTEGER DEFAULT 0"),
            ("paused_reason", "ALTER TABLE friends ADD COLUMN paused_reason TEXT DEFAULT ''"),
            ("notify_enabled", "ALTER TABLE friends ADD COLUMN notify_enabled INTEGER DEFAULT 1"),
        ]:
            if col not in cols:
                conn.execute(ddl)

        pcols = [r["name"] for r in conn.execute("PRAGMA table_info(payments)")]
        for col, ddl in [
            ("method", "ALTER TABLE payments ADD COLUMN method TEXT DEFAULT ''"),
            ("note", "ALTER TABLE payments ADD COLUMN note TEXT DEFAULT ''"),
            ("file_id", "ALTER TABLE payments ADD COLUMN file_id TEXT"),
        ]:
            if col not in pcols:
                conn.execute(ddl)

def log_activity(text):
    with db_conn() as conn:
        conn.execute("INSERT INTO activity (text) VALUES (?)", (text,))
        conn.execute("DELETE FROM activity WHERE id NOT IN (SELECT id FROM activity ORDER BY id DESC LIMIT 100)")

def get_activity(limit=10):
    with db_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM activity ORDER BY id DESC LIMIT ?", (limit,)).fetchall()]

def add_friend(name, monthly_amount, next_payment_date, tariff="", reminder_days=3,
               telegram_chat_id=None, note="", cycle_months=1, cycle_days=0):
    with db_conn() as conn:
        cur = conn.execute(
            """INSERT INTO friends (name, tariff, telegram_chat_id, monthly_amount,
               next_payment_date, reminder_days, note, cycle_months, cycle_days)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (name, tariff, telegram_chat_id, monthly_amount, next_payment_date,
             reminder_days, note, cycle_months, cycle_days))
        fid = cur.lastrowid
    log_activity(f"Добавлен друг: {name} ({monthly_amount} ₽)")
    return fid

def update_friend(friend_id, **fields):
    allowed = {
        "name", "tariff", "monthly_amount", "next_payment_date", "reminder_days",
        "telegram_chat_id", "username", "note", "reminded_for_date", "active",
        "pending_claim", "snooze_until", "paused", "paused_reason", "notify_enabled",
        "cycle_months", "cycle_days"
    }
    sets, vals = [], []
    for k, v in fields.items():
        if k in allowed:
            sets.append(f"{k} = ?")
            vals.append(v)
    if not sets:
        return
    vals.append(friend_id)
    with db_conn() as conn:
        conn.execute(f"UPDATE friends SET {', '.join(sets)} WHERE id = ?", vals)

def delete_friend(friend_id):
    with db_conn() as conn:
        conn.execute("UPDATE friends SET active = 0, pending_claim = 0 WHERE id = ?", (friend_id,))
    log_activity(f"Удалён друг ID={friend_id}")

def get_friend(friend_id):
    with db_conn() as conn:
        r = conn.execute("SELECT * FROM friends WHERE id = ?", (friend_id,)).fetchone()
        return dict(r) if r else None

def get_friend_by_chat_id(chat_id):
    with db_conn() as conn:
        r = conn.execute("SELECT * FROM friends WHERE telegram_chat_id = ? AND active = 1", (chat_id,)).fetchone()
        return dict(r) if r else None

def record_payment(friend_id, amount=None, method="", note="", file_id=None):
    with db_conn() as conn:
        f = conn.execute("SELECT * FROM friends WHERE id = ?", (friend_id,)).fetchone()
        if not f:
            raise ValueError("Друг не найден")
        pay_amount = float(amount) if amount is not None else float(f["monthly_amount"])
        ps = date.fromisoformat(f["next_payment_date"])
        base = max(ps, date.today())
        cm = f["cycle_months"] or 1
        cd = f["cycle_days"] or 0
        pe = base + (relativedelta(days=cd) if cd > 0 else relativedelta(months=cm))
        conn.execute(
            """INSERT INTO payments (friend_id, amount, paid_at, period_start, period_end, method, note, file_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (friend_id, pay_amount, datetime.now().isoformat(), ps.isoformat(), pe.isoformat(),
             method, note, file_id))
        conn.execute(
            """UPDATE friends
               SET next_payment_date = ?, reminded_for_date = NULL, snooze_until = NULL,
                   pending_claim = 0, paused = 0, paused_reason = ''
               WHERE id = ?""",
            (pe.isoformat(), friend_id))
    log_activity(f"Оплата: {f['name']} — {pay_amount} ₽ → след. {pe.isoformat()}")
    return dict(f)

def list_friends(include_paused=True):
    with db_conn() as conn:
        if include_paused:
            rows = conn.execute("SELECT * FROM friends WHERE active = 1 ORDER BY next_payment_date").fetchall()
        else:
            rows = conn.execute("SELECT * FROM friends WHERE active = 1 AND paused = 0 ORDER BY next_payment_date").fetchall()
        return [dict(r) for r in rows]

def search_friends(query):
    q = f"%{query.strip()}%"
    with db_conn() as conn:
        rows = conn.execute(
            """SELECT * FROM friends
               WHERE active = 1 AND (name LIKE ? OR tariff LIKE ? OR note LIKE ? OR username LIKE ? OR CAST(telegram_chat_id AS TEXT) LIKE ?)
               ORDER BY name""",
            (q, q, q, q, q)).fetchall()
        return [dict(r) for r in rows]

def get_history(friend_id=None, limit=20):
    with db_conn() as conn:
        if friend_id:
            rows = conn.execute(
                """SELECT p.*, f.name FROM payments p
                   JOIN friends f ON f.id = p.friend_id
                   WHERE p.friend_id = ? ORDER BY p.paid_at DESC LIMIT ?""",
                (friend_id, limit)).fetchall()
        else:
            rows = conn.execute(
                """SELECT p.*, f.name FROM payments p
                   JOIN friends f ON f.id = p.friend_id
                   ORDER BY p.paid_at DESC LIMIT ?""",
                (limit,)).fetchall()
        return [dict(r) for r in rows]

def create_claim(friend_id, file_id=None, file_type="", comment=""):
    with db_conn() as conn:
        f = conn.execute("SELECT * FROM friends WHERE id = ?", (friend_id,)).fetchone()
        if not f:
            raise ValueError("Друг не найден")
        if f["pending_claim"]:
            raise ValueError("Заявка уже отправлена")
        conn.execute(
            "INSERT INTO claims (friend_id, amount, comment, file_id, file_type) VALUES (?, ?, ?, ?, ?)",
            (friend_id, f["monthly_amount"], comment, file_id, file_type))
        conn.execute("UPDATE friends SET pending_claim = 1 WHERE id = ?", (friend_id,))
    log_activity(f"Заявка об оплате от {f['name']}")

def get_pending_claims():
    with db_conn() as conn:
        rows = conn.execute(
            """SELECT c.*, f.name, f.tariff, f.telegram_chat_id, f.next_payment_date
               FROM claims c JOIN friends f ON f.id = c.friend_id
               WHERE c.status = 'pending' ORDER BY c.id DESC""").fetchall()
        return [dict(r) for r in rows]

def get_latest_pending_claim(friend_id):
    with db_conn() as conn:
        r = conn.execute(
            """SELECT * FROM claims WHERE friend_id = ? AND status = 'pending'
               ORDER BY id DESC LIMIT 1""", (friend_id,)).fetchone()
        return dict(r) if r else None

def resolve_claim(friend_id, approved=True, note="", custom_amount=None):
    file_id = None
    method = ""
    with db_conn() as conn:
        c = conn.execute(
            "SELECT * FROM claims WHERE friend_id = ? AND status = 'pending' ORDER BY id DESC LIMIT 1",
            (friend_id,)).fetchone()
        status = "approved" if approved else "rejected"
        if c:
            conn.execute(
                "UPDATE claims SET status = ?, resolved_at = ?, resolution_note = ? WHERE id = ?",
                (status, datetime.now().isoformat(), note, c["id"]))
            file_id = c["file_id"]
            method = "Заявка друга"
        else:
            method = "Подтверждено админом"
        if not approved:
            conn.execute("UPDATE friends SET pending_claim = 0 WHERE id = ?", (friend_id,))
    if approved:
        record_payment(friend_id, amount=custom_amount, method=method, note=note, file_id=file_id)
    log_activity(f"Заявка {'подтверждена' if approved else 'отклонена'} (ID={friend_id})")

def get_stats():
    fs = list_friends()
    active_fs = [f for f in fs if not f["paused"]]
    total_month = sum(f["monthly_amount"] for f in active_fs)
    overdue_cnt, overdue_sum, soon_cnt, paused_cnt, claims_cnt, linked_cnt = 0, 0.0, 0, 0, 0, 0
    today = date.today()
    for f in fs:
        if f["pending_claim"]: claims_cnt += 1
        if f["telegram_chat_id"]: linked_cnt += 1
        if f["paused"]:
            paused_cnt += 1
            continue
        d = date.fromisoformat(f["next_payment_date"])
        left = (d - today).days
        if left < 0:
            overdue_cnt += 1
            overdue_sum += f["monthly_amount"]
        elif left <= f["reminder_days"]:
            soon_cnt += 1
    with db_conn() as conn:
        total_collected = conn.execute("SELECT COALESCE(SUM(amount), 0) AS s FROM payments").fetchone()["s"]
        month_prefix = f"{today.year}-{today.month:02d}"
        month_collected = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS s FROM payments WHERE paid_at LIKE ?",
            (month_prefix + "%",)).fetchone()["s"]
        payments_cnt = conn.execute("SELECT COUNT(*) AS c FROM payments").fetchone()["c"]
    return {
        "total_friends": len(fs),
        "active_friends": len(active_fs),
        "paused": paused_cnt,
        "linked": linked_cnt,
        "claims": claims_cnt,
        "overdue_cnt": overdue_cnt,
        "overdue_sum": overdue_sum,
        "soon_cnt": soon_cnt,
        "total_month": total_month,
        "total_collected": total_collected,
        "month_collected": month_collected,
        "payments_cnt": payments_cnt,
    }

def get_owner():
    with db_conn() as conn:
        r = conn.execute("SELECT value FROM settings WHERE key = 'owner'").fetchone()
        return int(r["value"]) if r else None

def set_owner(chat_id):
    with db_conn() as conn:
        conn.execute("INSERT INTO settings (key, value) VALUES ('owner', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (str(chat_id),))

def get_setting(key, default=None):
    with db_conn() as conn:
        r = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return r["value"] if r else default

def set_setting(key, value):
    with db_conn() as conn:
        conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, str(value)))
