from datetime import datetime, date
from apscheduler.schedulers.asyncio import AsyncIOScheduler
import database as db
from keyboards import friend_reminder_kb

async def check_payments(bot):
    owner = db.get_owner()
    now_hour = datetime.now().hour
    try:
        target_hour = int(db.get_setting("reminder_hour", "10"))
    except ValueError:
        target_hour = 10
    if now_hour != target_hour:
        return

    with db.get_conn() as conn:
        due = [dict(r) for r in conn.execute("""
            SELECT * FROM friends
            WHERE active = 1 AND paused = 0
              AND date(next_payment_date) <= date('now', '+' || reminder_days || ' days')
              AND date(next_payment_date) >= date('now')
              AND (reminded_for_date IS NULL OR reminded_for_date != next_payment_date)
        """).fetchall()]
        overdue = [dict(r) for r in conn.execute("""
            SELECT * FROM friends
            WHERE active = 1 AND paused = 0
              AND date(next_payment_date) < date('now')
              AND (reminded_for_date IS NULL OR reminded_for_date != next_payment_date)
        """).fetchall()]

    today_iso = date.today().isoformat()

    for f in due:
        if f.get("snooze_until") and f["snooze_until"] > today_iso:
            continue
        friend_chat = f["telegram_chat_id"]
        sent_to_friend = False
        if friend_chat and not f["pending_claim"]:
            try:
                msg = (
                    f"🔔 <b>Напоминание об оплате VPN</b>\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"👤 {f['name']}\n"
                    f"💰 Сумма: <b>{f['monthly_amount']} ₽</b>\n"
                    f"📅 Дата: <code>{f['next_payment_date']}</code>"
                )
                if f["tariff"]: msg += f"\n🏷 Тариф: <b>{f['tariff']}</b>"
                await bot.send_message(friend_chat, msg, parse_mode="HTML", reply_markup=friend_reminder_kb(f["id"]))
                sent_to_friend = True
            except Exception:
                if owner:
                    try:
                        await bot.send_message(owner, f"⚠️ Не смог написать другу <b>{f['name']}</b> (возможно, заблокировал бота).", parse_mode="HTML")
                    except Exception:
                        pass
        if owner and owner != friend_chat:
            try:
                if not sent_to_friend:
                    msg = f"🔔 <b>{f['name']}</b>: оплата VPN <code>{f['next_payment_date']}</code> — <b>{f['monthly_amount']} ₽</b>"
                    if f["tariff"]: msg += f"\n🏷 {f['tariff']}"
                    await bot.send_message(owner, msg, parse_mode="HTML")
            except Exception:
                pass
        db.update_friend(f["id"], reminded_for_date=f["next_payment_date"])

    for f in overdue:
        if f.get("snooze_until") and f["snooze_until"] > today_iso:
            continue
        friend_chat = f["telegram_chat_id"]
        sent_to_friend = False
        if friend_chat and not f["pending_claim"]:
            try:
                msg = (
                    f"⚠️ <b>Просрочена оплата VPN!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"👤 {f['name']}\n"
                    f"💰 Сумма: <b>{f['monthly_amount']} ₽</b>\n"
                    f"📅 Дата была: <code>{f['next_payment_date']}</code>\n\n"
                    f"Оплати и нажми кнопку ниже 👇"
                )
                await bot.send_message(friend_chat, msg, parse_mode="HTML", reply_markup=friend_reminder_kb(f["id"]))
                sent_to_friend = True
            except Exception:
                if owner:
                    try:
                        await bot.send_message(owner, f"⚠️ Не смог написать другу <b>{f['name']}</b> (просрочка).", parse_mode="HTML")
                    except Exception:
                        pass
        if owner and owner != friend_chat:
            try:
                if not sent_to_friend:
                    await bot.send_message(owner, f"⚠️ <b>Просрочка:</b> {f['name']} — {f['monthly_amount']} ₽ (<code>{f['next_payment_date']}</code>)", parse_mode="HTML")
            except Exception:
                pass
        db.update_friend(f["id"], reminded_for_date=f["next_payment_date"])

def setup_scheduler(bot):
    s = AsyncIOScheduler(timezone="Europe/Moscow")
    # Проверяем каждый час в :00, внутри сверяем с выбранным часом из настроек
    s.add_job(check_payments, trigger="cron", minute=0, args=[bot], id="hourly_check", replace_existing=True)
    return s
