from apscheduler.schedulers.asyncio import AsyncIOScheduler
import database as db

async def check_payments(bot):
    owner = db.get_owner()
    with db.get_conn() as conn:
        due = [dict(r) for r in conn.execute("""
            SELECT * FROM friends
            WHERE active = 1
              AND date(next_payment_date) <= date('now', '+' || reminder_days || ' days')
              AND date(next_payment_date) >= date('now')
              AND (reminded_for_date IS NULL OR reminded_for_date != next_payment_date)
        """).fetchall()]
        overdue = [dict(r) for r in conn.execute("""
            SELECT * FROM friends
            WHERE active = 1
              AND date(next_payment_date) < date('now')
              AND (reminded_for_date IS NULL OR reminded_for_date != next_payment_date)
        """).fetchall()]

    for f in due:
        target = f["telegram_chat_id"] or owner
        if target:
            try:
                msg = f"🔔 {f['name']}, оплата VPN {f['next_payment_date']}. Сумма: {f['monthly_amount']} ₽"
                if f["tariff"]: msg += f"\nТариф: {f['tariff']}"
                await bot.send_message(target, msg)
            except Exception:
                pass
        db.update_friend(f["id"], reminded_for_date=f["next_payment_date"])

    for f in overdue:
        target = f["telegram_chat_id"] or owner
        if target:
            try:
                await bot.send_message(target,
                    f"⚠️ Просрочена оплата VPN от {f['name']} ({f['next_payment_date']}, {f['monthly_amount']} ₽)")
            except Exception:
                pass
        db.update_friend(f["id"], reminded_for_date=f["next_payment_date"])

def setup_scheduler(bot):
    s = AsyncIOScheduler(timezone="Europe/Moscow")
    s.add_job(check_payments, trigger="cron", hour=10, minute=0, args=[bot],
              id="daily_check", replace_existing=True)
    return s
