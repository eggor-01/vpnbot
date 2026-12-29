import os
from datetime import date, datetime
from dateutil.relativedelta import relativedelta
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from aiogram.types import FSInputFile
import database as db
from keyboards import friend_reminder_kb

async def hourly_job(bot):
    now_hour = db.now_msk().hour
    owner = db.get_owner()
    today_iso = db.today_msk().isoformat()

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
            file = FSInputFile("vpn_payments.db", filename=f"auto_backup_{today_iso}.db")
            await bot.send_document(owner, file, caption=f"💾 Ежедневный автобэкап базы ({today_iso}).")
        except Exception:
            pass

    # 2) Многоэтапные напоминания
    if now_hour != rem_hour:
        return

    fs = db.list_friends()
    sent_friends = 0
    failed_friends = 0
    sent_owner = 0
    today = db.today_msk()

    for f in fs:
        if f["paused"] or not f.get("notify_enabled", 1) or f.get("pending_claim"):
            continue
        if f.get("snooze_until") and f["snooze_until"] > today_iso:
            continue

        d_next = date.fromisoformat(f["next_payment_date"])
        left = (d_next - today).days
        stage = None
        prefix = "🔔 <b>Напоминание об оплате VPN</b>"
        extra = ""

        if left == -1:
            stage = "overdue_1"
            prefix = "⚠️ <b>Оплата просрочена на 1 день</b>"
        elif left <= -3:
            weeks = abs(left) // 7
            stage = f"overdue_3w{weeks}"
            prefix = f"⚠️ <b>Просрочена оплата VPN ({abs(left)} дн.)</b>"
        elif left == 0:
            stage = "today"
            prefix = "🔥 <b>Сегодня день оплаты VPN!</b>"
        elif left == 1 and f["reminder_days"] >= 1:
            stage = "pre_1"
            prefix = "🔔 <b>Напоминание: оплата VPN завтра</b>"
        elif 1 < left <= f["reminder_days"]:
            stage = "pre"
            prefix = f"🔔 <b>Напоминание: оплата VPN через {left} дн.</b>"
        elif left < 0 and abs(left) in (2,):
            stage = "overdue_2"
            prefix = "⚠️ <b>Оплата просрочена на 2 дня</b>"

        if not stage:
            continue

        expected_stage = f"{f['next_payment_date']}:{stage}"
        if f.get("reminded_stage") == expected_stage:
            continue

        msg = (
            f"{prefix}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 {f['name']}\n"
            f"💰 Сумма: <b>{f['monthly_amount']} ₽</b>\n"
            f"📅 Дата: <code>{f['next_payment_date']}</code>"
        )
        if f.get("tariff"):
            msg += f"\n🏷 Тариф: <b>{f['tariff']}</b>"
        if extra:
            msg += f"\n\n{extra}"

        chat_id = f["telegram_chat_id"]
        delivered = False
        if chat_id:
            try:
                await bot.send_message(chat_id, msg, parse_mode="HTML", reply_markup=friend_reminder_kb(f["id"]))
                delivered = True
                sent_friends += 1
            except Exception:
                failed_friends += 1
                if owner:
                    try:
                        await bot.send_message(owner, f"⚠️ Не смог написать <b>{f['name']}</b> (возможно, заблокировал бота).", parse_mode="HTML")
                    except Exception:
                        pass
        if not delivered and owner and owner != chat_id:
            try:
                await bot.send_message(owner, msg, parse_mode="HTML")
                sent_owner += 1
            except Exception:
                pass
        db.update_friend(f["id"], reminded_for_date=f["next_payment_date"], reminded_stage=expected_stage)

    if owner and (sent_friends or sent_owner or failed_friends):
        try:
            summary = (
                "📬 <b>Итог рассылки напоминаний</b>\n"
                f"✅ Друзьям отправлено: <b>{sent_friends}</b>\n"
                f"👤 Тебе (у кого нет TG): <b>{sent_owner}</b>\n"
                f"❌ Ошибок доставки: <b>{failed_friends}</b>"
            )
            await bot.send_message(owner, summary, parse_mode="HTML")
        except Exception:
            pass

def setup_scheduler(bot):
    s = AsyncIOScheduler(timezone="Europe/Moscow")
    s.add_job(hourly_job, trigger="cron", minute=0, args=[bot], id="hourly_job", replace_existing=True)
    return s
