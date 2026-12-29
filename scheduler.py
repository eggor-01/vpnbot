import os
from datetime import datetime, date
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from aiogram.types import FSInputFile
import database as db
from keyboards import friend_reminder_kb

async def hourly_job(bot):
    now_hour = datetime.now().hour
    owner = db.get_owner()
    today_iso = date.today().isoformat()

    try:
        rem_hour = int(db.get_setting("reminder_hour", "10"))
    except ValueError:
        rem_hour = 10

    try:
        backup_hour = int(db.get_setting("backup_hour", "3"))
    except ValueError:
        backup_hour = 3

    # 1) Автобэкап в чат админа
    if now_hour == backup_hour and owner and os.path.exists("vpn_payments.db"):
        try:
            file = FSInputFile("vpn_payments.db", filename=f"auto_backup_{date.today().isoformat()}.db")
            await bot.send_document(owner, file, caption="💾 Ежедневный автобэкап базы данных.")
        except Exception:
            pass

    # 2) Напоминания и просрочки
    if now_hour != rem_hour:
        return

    with db.db_conn() as conn:
        due = [dict(r) for r in conn.execute("""
            SELECT * FROM friends
            WHERE active = 1 AND paused = 0 AND notify_enabled = 1
              AND date(next_payment_date) <= date('now', '+' || reminder_days || ' days')
              AND date(next_payment_date) >= date('now')
              AND (reminded_for_date IS NULL OR reminded_for_date != next_payment_date)
        """).fetchall()]
        overdue = [dict(r) for r in conn.execute("""
            SELECT * FROM friends
            WHERE active = 1 AND paused = 0 AND notify_enabled = 1
              AND date(next_payment_date) < date('now')
              AND (reminded_for_date IS NULL OR reminded_for_date != next_payment_date)
        """).fetchall()]

    for f in due:
        if f.get("snooze_until") and f["snooze_until"] > today_iso:
            continue
        if f.get("pending_claim"):
            continue
        friend_chat = f["telegram_chat_id"]
        sent = False
        if friend_chat:
            try:
                msg = (
                    f"🔔 <b>Напоминание об оплате VPN</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"👤 {f['name']}\n"
                    f"💰 Сумма: <b>{f['monthly_amount']} ₽</b>\n"
                    f"📅 Дата: <code>{f['next_payment_date']}</code>"
                )
                if f["tariff"]: msg += f"\n🏷 Тариф: <b>{f['tariff']}</b>"
                await bot.send_message(friend_chat, msg, parse_mode="HTML", reply_markup=friend_reminder_kb(f["id"]))
                sent = True
            except Exception:
                if owner:
                    try:
                        await bot.send_message(owner, f"⚠️ Не смог написать другу <b>{f['name']}</b> (заблокировал бота?).", parse_mode="HTML")
                    except Exception:
                        pass
        if owner and owner != friend_chat and not sent:
            try:
                await bot.send_message(owner, f"🔔 <b>{f['name']}</b>: оплата <code>{f['next_payment_date']}</code> — <b>{f['monthly_amount']} ₽</b>", parse_mode="HTML")
            except Exception:
                pass
        db.update_friend(f["id"], reminded_for_date=f["next_payment_date"], snooze_until=None)

    for f in overdue:
        if f.get("snooze_until") and f["snooze_until"] > today_iso:
            continue
        if f.get("pending_claim"):
            continue
        friend_chat = f["telegram_chat_id"]
        sent = False
        if friend_chat:
            try:
                msg = (
                    f"⚠️ <b>Просрочена оплата VPN!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"👤 {f['name']}\n"
                    f"💰 Сумма: <b>{f['monthly_amount']} ₽</b>\n"
                    f"📅 Дата была: <code>{f['next_payment_date']}</code>\n\n"
                    f"Оплати и нажми кнопку ниже 👇"
                )
                await bot.send_message(friend_chat, msg, parse_mode="HTML", reply_markup=friend_reminder_kb(f["id"]))
                sent = True
            except Exception:
                if owner:
                    try:
                        await bot.send_message(owner, f"⚠️ Не смог написать другу <b>{f['name']}</b> (просрочка).", parse_mode="HTML")
                    except Exception:
                        pass
        if owner and owner != friend_chat and not sent:
            try:
                await bot.send_message(owner, f"⚠️ <b>Просрочка:</b> {f['name']} — {f['monthly_amount']} ₽", parse_mode="HTML")
            except Exception:
                pass
        db.update_friend(f["id"], reminded_for_date=f["next_payment_date"], snooze_until=None)

def setup_scheduler(bot):
    s = AsyncIOScheduler(timezone="Europe/Moscow")
    s.add_job(hourly_job, trigger="cron", minute=0, args=[bot], id="hourly_job", replace_existing=True)
    return s
