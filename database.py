import sqlite3
from contextlib import contextmanager
from datetime import datetime, date
from zoneinfo import ZoneInfo
from dateutil.relativedelta import relativedelta

DB_PATH = "vpn_payments.db"
MSK = ZoneInfo("Europe/Moscow")

def now_msk():
    return datetime.now(MSK)

def today_msk():
    return now_msk().date()

@contextmanager
def db_conn():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.execute("PRAGMA journal_mode = WAL")
    except Exception:
        pass
    conn.execute("PRAGMA busy_timeout = 5000")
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
            reminded_stage TEXT DEFAULT '',
            snooze_until TEXT,
            pending_claim INTEGER NOT NULL DEFAULT 0,
            pending_type TEXT DEFAULT '',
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
            claim_type TEXT NOT NULL DEFAULT 'payment',
            amount REAL DEFAULT 0,
            comment TEXT DEFAULT '',
            file_id TEXT,
            file_type TEXT DEFAULT '',
            new_tariff TEXT DEFAULT '',
            new_amount REAL DEFAULT 0,
            new_months INTEGER DEFAULT 0,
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
            ("reminded_stage", "ALTER TABLE friends ADD COLUMN reminded_stage TEXT DEFAULT ''"),
            ("snooze_until", "ALTER TABLE friends ADD COLUMN snooze_until TEXT"),
            ("pending_claim", "ALTER TABLE friends ADD COLUMN pending_claim INTEGER DEFAULT 0"),
            ("pending_type", "ALTER TABLE friends ADD COLUMN pending_type TEXT DEFAULT ''"),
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

        ccols = [r["name"] for r in conn.execute("PRAGMA table_info(claims)")]
        for col, ddl in [
            ("claim_type", "ALTER TABLE claims ADD COLUMN claim_type TEXT DEFAULT 'payment'"),
            ("new_tariff", "ALTER TABLE claims ADD COLUMN new_tariff TEXT DEFAULT ''"),
            ("new_amount", "ALTER TABLE claims ADD COLUMN new_amount REAL DEFAULT 0"),
            ("new_months", "ALTER TABLE claims ADD COLUMN new_months INTEGER DEFAULT 0"),
        ]:
            if col not in ccols:
                conn.execute(ddl)

def log_activity(text):
    with db_conn() as conn:
        conn.execute("INSERT INTO activity (text) VALUES (?)", (text,))
        conn.execute("DELETE FROM activity WHERE id NOT IN (SELECT id FROM activity ORDER BY id DESC LIMIT 100)")

def get_activity(limit=5):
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
        "telegram_chat_id", "username", "note", "reminded_for_date", "reminded_stage",
        "active", "pending_claim", "pending_type", "snooze_until", "paused",
        "paused_reason", "notify_enabled", "cycle_months", "cycle_days"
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
        f = conn.execute("SELECT name FROM friends WHERE id = ?", (friend_id,)).fetchone()
        conn.execute("UPDATE friends SET active = 0, pending_claim = 0, pending_type = '' WHERE id = ?", (friend_id,))
    if f:
        log_activity(f"Удалён друг: {f['name']}")

def get_friend(friend_id):
    with db_conn() as conn:
        r = conn.execute("SELECT * FROM friends WHERE id = ?", (friend_id,)).fetchone()
        return dict(r) if r else None

def get_friend_by_chat_id(chat_id):
    with db_conn() as conn:
        r = conn.execute("SELECT * FROM friends WHERE telegram_chat_id = ? AND active = 1", (chat_id,)).fetchone()
        return dict(r) if r else None

def calc_next_date(base_date_iso, cycle_months, cycle_days):
    ps = date.fromisoformat(base_date_iso)
    base = max(ps, today_msk())
    cm = cycle_months or 1
    cd = cycle_days or 0
    if cd > 0:
        return ps, base + relativedelta(days=cd)
    return ps, base + relativedelta(months=cm)

def _insert_payment(conn, friend_row, amount=None, method="", note="", file_id=None):
    pay_amount = float(amount) if amount is not None else float(friend_row["monthly_amount"])
    ps, pe = calc_next_date(friend_row["next_payment_date"], friend_row["cycle_months"], friend_row["cycle_days"])
    cur = conn.execute(
        """INSERT INTO payments (friend_id, amount, paid_at, period_start, period_end, method, note, file_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (friend_row["id"], pay_amount, now_msk().isoformat(), ps.isoformat(), pe.isoformat(),
         method, note, file_id))
    pid = cur.lastrowid
    conn.execute(
        """UPDATE friends
           SET next_payment_date = ?, reminded_for_date = NULL, reminded_stage = '',
               snooze_until = NULL, pending_claim = 0, pending_type = '',
               paused = 0, paused_reason = ''
           WHERE id = ?""",
        (pe.isoformat(), friend_row["id"]))
    return pid, pay_amount, ps.isoformat(), pe.isoformat()

def record_payment(friend_id, amount=None, method="", note="", file_id=None):
    with db_conn() as conn:
        f = conn.execute("SELECT * FROM friends WHERE id = ?", (friend_id,)).fetchone()
        if not f:
            raise ValueError("Друг не найден")
        pid, pay_amount, ps, pe = _insert_payment(conn, dict(f), amount, method, note, file_id)
        conn.execute(
            "INSERT INTO settings (key, value) VALUES ('last_payment_id', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(pid),))
        fname = f["name"]
    log_activity(f"Оплата: {fname} — {pay_amount} ₽ → след. {pe}")
    return get_friend(friend_id)

def undo_last_payment():
    with db_conn() as conn:
        r = conn.execute("SELECT value FROM settings WHERE key = 'last_payment_id'").fetchone()
        if not r:
            return None
        pid = int(r["value"])
        p = conn.execute("SELECT * FROM payments WHERE id = ?", (pid,)).fetchone()
        if not p:
            return None
        fid = p["friend_id"]
        conn.execute("DELETE FROM payments WHERE id = ?", (pid,))
        conn.execute(
            """UPDATE friends
               SET next_payment_date = ?, reminded_for_date = NULL, reminded_stage = '',
                   pending_claim = 0, pending_type = ''
               WHERE id = ?""",
            (p["period_start"], fid))
        conn.execute("DELETE FROM settings WHERE key = 'last_payment_id'")
        f = conn.execute("SELECT * FROM friends WHERE id = ?", (fid,)).fetchone()
    log_activity(f"Отменена последняя оплата (ID={pid})")
    return dict(f) if f else None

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

def get_friend_stats(friend_id):
    with db_conn() as conn:
        r = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(SUM(amount),0) AS total, MAX(paid_at) AS last_paid FROM payments WHERE friend_id = ?",
            (friend_id,)).fetchone()
        return dict(r) if r else {"cnt": 0, "total": 0, "last_paid": None}

def create_claim(friend_id, claim_type='payment', amount=None, comment='', file_id=None,
                 file_type='', new_tariff='', new_amount=0, new_months=0):
    with db_conn() as conn:
        f = conn.execute("SELECT * FROM friends WHERE id = ?", (friend_id,)).fetchone()
        if not f:
            raise ValueError("Друг не найден")
        if f["pending_claim"]:
            raise ValueError("У тебя уже есть активная заявка. Дождись ответа или отмени её.")
        amt = float(amount) if amount is not None else float(f["monthly_amount"])
        conn.execute(
            """INSERT INTO claims (friend_id, claim_type, amount, comment, file_id, file_type, new_tariff, new_amount, new_months)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (friend_id, claim_type, amt, comment, file_id, file_type, new_tariff, new_amount, new_months))
        conn.execute("UPDATE friends SET pending_claim = 1, pending_type = ? WHERE id = ?", (claim_type, friend_id))
        fname = f["name"]
    log_activity(f"Заявка ({claim_type}) от {fname}")
    return fname

def cancel_own_claim(friend_id):
    with db_conn() as conn:
        c = conn.execute(
            "SELECT id FROM claims WHERE friend_id = ? AND status = 'pending' ORDER BY id DESC LIMIT 1",
            (friend_id,)).fetchone()
        if c:
            conn.execute("UPDATE claims SET status = 'cancelled', resolved_at = ? WHERE id = ?",
                         (now_msk().isoformat(), c["id"]))
        conn.execute("UPDATE friends SET pending_claim = 0, pending_type = '' WHERE id = ?", (friend_id,))

def get_pending_claims():
    with db_conn() as conn:
        rows = conn.execute(
            """SELECT c.*, f.name, f.tariff, f.telegram_chat_id, f.next_payment_date, f.monthly_amount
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
    claim = get_latest_pending_claim(friend_id)
    f = get_friend(friend_id)
    if not f:
        return None
    ctype = claim["claim_type"] if claim else (f["pending_type"] or "payment")
    file_id = claim["file_id"] if claim else None

    with db_conn() as conn:
        status = "approved" if approved else "rejected"
        if claim:
            conn.execute(
                "UPDATE claims SET status = ?, resolved_at = ?, resolution_note = ? WHERE id = ?",
                (status, now_msk().isoformat(), note, claim["id"]))
        if not approved:
            conn.execute("UPDATE friends SET pending_claim = 0, pending_type = '' WHERE id = ?", (friend_id,))

    if approved:
        if ctype == "payment":
            method = "Заявка друга" if claim else "Подтверждено админом"
            record_payment(friend_id, amount=custom_amount, method=method, note=note, file_id=file_id)
        elif ctype == "pause":
            reason = claim["comment"] if claim and claim["comment"] else "Пауза по заявке"
            update_friend(friend_id, paused=1, paused_reason=reason, pending_claim=0, pending_type="")
            log_activity(f"Одобрена пауза: {f['name']}")
        elif ctype == "tariff":
            fields = {"pending_claim": 0, "pending_type": ""}
            if claim:
                if claim["new_tariff"]: fields["tariff"] = claim["new_tariff"]
                if claim["new_amount"]: fields["monthly_amount"] = claim["new_amount"]
                if claim["new_months"]: fields["cycle_months"] = claim["new_months"]; fields["cycle_days"] = 0
            update_friend(friend_id, **fields)
            log_activity(f"Одобрена смена тарифа: {f['name']}")
    log_activity(f"Заявка ({ctype}) {'подтверждена' if approved else 'отклонена'}: {f['name']}")
    return get_friend(friend_id)

def get_stats():
    fs = list_friends()
    active_fs = [f for f in fs if not f["paused"]]
    total_month = sum(f["monthly_amount"] for f in active_fs)
    overdue_cnt, overdue_sum, soon_cnt, today_cnt, paused_cnt, claims_cnt, linked_cnt = 0, 0.0, 0, 0, 0, 0, 0
    today = today_msk()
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
        elif left == 0:
            today_cnt += 1
            soon_cnt += 1
        elif left <= f["reminder_days"]:
            soon_cnt += 1
    with db_conn() as conn:
        total_collected = conn.execute("SELECT COALESCE(SUM(amount), 0) AS s FROM payments").fetchone()["s"]
        month_prefix = f"{today.year}-{today.month:02d}"
        month_collected = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS s FROM payments WHERE paid_at LIKE ?",
            (month_prefix + "%",)).fetchone()["s"]
        payments_cnt = conn.execute("SELECT COUNT(*) AS c FROM payments").fetchone()["c"]
        last_p = conn.execute("SELECT value FROM settings WHERE key = 'last_payment_id'").fetchone()
    return {
        "total_friends": len(fs),
        "active_friends": len(active_fs),
        "paused": paused_cnt,
        "linked": linked_cnt,
        "claims": claims_cnt,
        "overdue_cnt": overdue_cnt,
        "overdue_sum": overdue_sum,
        "soon_cnt": soon_cnt,
        "today_cnt": today_cnt,
        "total_month": total_month,
        "total_collected": total_collected,
        "month_collected": month_collected,
        "payments_cnt": payments_cnt,
        "has_undo": bool(last_p),
    }

def get_timeline():
    fs = [f for f in list_friends() if not f["paused"]]
    today = today_msk()
    groups = {"overdue": [], "today": [], "tomorrow": [], "week": [], "month": [], "later": []}
    for f in fs:
        d = date.fromisoformat(f["next_payment_date"])
        left = (d - today).days
        if left < 0: groups["overdue"].append(f)
        elif left == 0: groups["today"].append(f)
        elif left == 1: groups["tomorrow"].append(f)
        elif left <= 7: groups["week"].append(f)
        elif left <= 30: groups["month"].append(f)
        else: groups["later"].append(f)
    return groups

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
