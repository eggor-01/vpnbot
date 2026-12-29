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
        friend_chat = f["telegram_chat_id"]
        sent_to_friend = False
        if friend_chat:
            try:
                msg = f"🔔 {f['name']}, напоминаю про оплату VPN.\nДата: {f['next_payment_date']}\nСумма: {f['monthly_amount']} ₽"
                if f["tariff"]: msg += f"\nТариф: {f['tariff']}"
                msg += "\n\nКогда оплатишь — нажми /start и кнопку «✅ Я оплатил»."
                await bot.send_message(friend_chat, msg)
                sent_to_friend = True
            except Exception:
                if owner:
                    try:
                        await bot.send_message(owner, f"⚠️ Не смог написать другу {f['name']} (возможно, заблокировал бота). Напомни вручную.")
                    except Exception:
                        pass
        if owner and owner != friend_chat:
            try:
                if sent_to_friend:
                    await bot.send_message(owner, f"🔔 Напоминание отправлено другу {f['name']} ({f['next_payment_date']}, {f['monthly_amount']} ₽).")
                else:
                    msg = f"🔔 {f['name']}, оплата VPN {f['next_payment_date']}. Сумма: {f['monthly_amount']} ₽"
                    if f["tariff"]: msg += f"\nТариф: {f['tariff']}"
                    await bot.send_message(owner, msg)
            except Exception:
                pass
        db.update_friend(f["id"], reminded_for_date=f["next_payment_date"])

    for f in overdue:
        friend_chat = f["telegram_chat_id"]
        sent_to_friend = False
        if friend_chat:
            try:
                await bot.send_message(friend_chat,
                    f"⚠️ Просрочена оплата VPN!\nДата: {f['next_payment_date']}\nСумма: {f['monthly_amount']} ₽\n\nОплати и нажми /start → «✅ Я оплатил».")
                sent_to_friend = True
            except Exception:
                if owner:
                    try:
                        await bot.send_message(owner, f"⚠️ Не смог написать другу {f['name']} (просрочка). Напомни вручную.")
                    except Exception:
                        pass
        if owner and owner != friend_chat:
            try:
                if sent_to_friend:
                    await bot.send_message(owner, f"⚠️ Другу {f['name']} отправлено напоминание о просрочке ({f['monthly_amount']} ₽).")
                else:
                    await bot.send_message(owner, f"⚠️ Просрочена оплата VPN от {f['name']} ({f['next_payment_date']}, {f['monthly_amount']} ₽)")
            except Exception:
                pass
        db.update_friend(f["id"], reminded_for_date=f["next_payment_date"])

def setup_scheduler(bot):
    s = AsyncIOScheduler(timezone="Europe/Moscow")
    s.add_job(check_payments, trigger="cron", hour=10, minute=0, args=[bot],
              id="daily_check", replace_existing=True)
    return s
