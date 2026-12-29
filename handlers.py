import os
import io
import csv
from datetime import date, datetime
from dateutil.relativedelta import relativedelta
from aiogram import Router, F
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery, FSInputFile, BufferedInputFile
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

import database as db
from keyboards import (
    main_menu, back_menu_kb, friends_list_kb, friend_card_kb, edit_friend_kb,
    claims_list_kb, confirm_pay_kb, reports_menu_kb, settings_menu_kb,
    friend_menu_kb, friend_reminder_kb, status_icon
)

router = Router()

class AddFriend(StatesGroup):
    name = State()
    tariff = State()
    amount = State()
    date = State()
    reminder = State()

class EditFriend(StatesGroup):
    value = State()

class SettingsStates(StatesGroup):
    paydet = State()
    hour = State()
    broadcast = State()

def fmt_money(x):
    return f"{int(x)} ₽" if float(x).is_integer() else f"{x:.2f} ₽"

def days_left_str(next_date):
    d = date.fromisoformat(next_date)
    n = (d - date.today()).days
    if n < 0: return f"🔴 <b>Просрочено на {abs(n)} дн.</b>"
    if n == 0: return "🟡 <b>Сегодня день оплаты!</b>"
    if n == 1: return "🟡 <b>Остался 1 день</b>"
    if n <= 7: return f"🟡 <b>Осталось {n} дн.</b>"
    return f"🟢 <b>Осталось {n} дн.</b>"

def parse_date_input(text):
    text = text.strip()
    today = date.today()
    if text.isdigit() and 1 <= int(text) <= 31:
        day = int(text)
        for offset in range(0, 13):
            try:
                candidate = (today.replace(day=1) + relativedelta(months=offset)).replace(day=day)
                if candidate > today:
                    return candidate
            except ValueError:
                continue
        raise ValueError("Не смог подобрать дату")
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d.%m.%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        d = datetime.strptime(text, "%d.%m").date()
        d = d.replace(year=today.year)
        if d < today:
            d = d.replace(year=today.year + 1)
        return d
    except ValueError:
        pass
    raise ValueError("Не понял дату. Введи день месяца (15) или ДД.ММ.ГГГГ")

def is_admin(user_id):
    owner = db.get_owner()
    return owner is None or user_id == owner

def friend_card_text(f):
    status = "🧊 <b>Заморожен</b>" if f["paused"] else days_left_str(f["next_payment_date"])
    claim = "\n💳 <i>Есть неподтверждённая заявка об оплате!</i>" if f["pending_claim"] else ""
    return (
        f"👤 <b>{f['name']}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🏷 Тариф: <b>{f['tariff'] or '—'}</b>\n"
        f"💰 Сумма: <b>{fmt_money(f['monthly_amount'])}</b>\n"
        f"📅 След. оплата: <code>{f['next_payment_date']}</code>\n"
        f"⏳ Статус: {status}\n"
        f"🔔 Напоминание: за <b>{f['reminder_days']} дн.</b>\n"
        f"📱 Telegram: {'<b>подключён</b> ✅' if f['telegram_chat_id'] else 'не подключён'}\n"
        f"📝 Заметка: <i>{f['note'] or '—'}</i>"
        f"{claim}"
    )

def friend_cabinet_text(f):
    status = "🧊 <b>Подписка приостановлена</b>" if f["paused"] else days_left_str(f["next_payment_date"])
    claim = "\n\n⏳ <i>Заявка об оплате отправлена админу. Ждём подтверждения...</i>" if f["pending_claim"] else ""
    return (
        f"👋 Привет, <b>{f['name']}</b>!\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🏷 Тариф: <b>{f['tariff'] or '—'}</b>\n"
        f"💰 Сумма оплаты: <b>{fmt_money(f['monthly_amount'])}</b>\n"
        f"📅 Дата следующей оплаты: <code>{f['next_payment_date']}</code>\n"
        f"⏳ Статус: {status}"
        f"{claim}"
    )

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    owner = db.get_owner()
    if owner is None:
        db.set_owner(message.chat.id)
        await message.answer("👋 Привет! Ты назначен <b>администратором</b> бота.\nВыбери действие:", parse_mode="HTML", reply_markup=main_menu())
        return

    parts = message.text.split()
    payload = parts[1] if len(parts) > 1 else ""

    if payload.startswith("bind_"):
        try:
            fid = int(payload.split("_")[1])
        except ValueError:
            await message.answer("❌ Ссылка неверная.")
            return
        f = db.get_friend(fid)
        if not f:
            await message.answer("❌ Друг не найден или удалён.")
            return
        db.update_friend(fid, telegram_chat_id=message.chat.id, reminded_for_date=None, snooze_until=None)
        f = db.get_friend(fid)
        paydet = db.get_setting("payment_details", "")
        extra = f"\n\n💳 <b>Реквизиты:</b>\n<code>{paydet}</code>" if paydet else ""
        await message.answer(
            friend_cabinet_text(f) + extra + "\n\nКогда оплатишь — нажми кнопку ниже 👇",
            parse_mode="HTML",
            reply_markup=friend_menu_kb(fid)
        )
        return

    if message.chat.id == owner:
        pending = sum(1 for f in db.list_friends() if f["pending_claim"])
        await message.answer("🏠 <b>Главное меню</b>\nВыбери раздел:", parse_mode="HTML", reply_markup=main_menu(pending))
        return

    f = db.get_friend_by_chat_id(message.chat.id)
    if f:
        await message.answer(friend_cabinet_text(f), parse_mode="HTML", reply_markup=friend_menu_kb(f["id"]))
    else:
        await message.answer("👋 Привет! Чтобы получать напоминания, перейди по персональной ссылке от администратора.")

@router.callback_query(F.data == "main_menu")
async def back(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.clear()
    pending = sum(1 for f in db.list_friends() if f["pending_claim"])
    await cb.message.edit_text("🏠 <b>Главное меню</b>\nВыбери раздел:", parse_mode="HTML", reply_markup=main_menu(pending))
    await cb.answer()

@router.callback_query(F.data == "dashboard")
async def dashboard(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fs = db.list_friends()
    active_fs = [f for f in fs if not f["paused"]]
    total = sum(f["monthly_amount"] for f in active_fs)
    overdue = 0
    soon = 0
    claims = 0
    for f in fs:
        if f["pending_claim"]: claims += 1
        if not f["paused"]:
            n = (date.fromisoformat(f["next_payment_date"]) - date.today()).days
            if n < 0: overdue += 1
            elif n <= f["reminder_days"]: soon += 1
    text = (
        "📊 <b>Панель управления</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"👥 Всего друзей: <b>{len(fs)}</b> (активных: <b>{len(active_fs)}</b>)\n"
        f"💰 Доход в месяц: <b>{fmt_money(total)}</b>\n"
        f"📈 Доход в год: <b>{fmt_money(total * 12)}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🔴 Просрочено: <b>{overdue}</b>\n"
        f"🟡 Скоро оплата: <b>{soon}</b>\n"
        f"💳 Ждут подтверждения: <b>{claims}</b>"
    )
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=back_menu_kb())
    await cb.answer()

@router.callback_query(F.data.startswith("fil_"))
async def friends_filtered(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    mode = cb.data.split("_")[1]
    fs = db.list_friends()
    today = date.today()
    if mode == "over":
        fs = [f for f in fs if not f["paused"] and (date.fromisoformat(f["next_payment_date"]) - today).days < 0]
        title = "🔴 <b>Должники</b>"
    elif mode == "soon":
        fs = [f for f in fs if not f["paused"] and 0 <= (date.fromisoformat(f["next_payment_date"]) - today).days <= f["reminder_days"]]
        title = "🟡 <b>Скоро оплата</b>"
    else:
        title = "👥 <b>Все друзья</b>"

    if not fs:
        await cb.message.edit_text(f"{title}\n\n<i>Список пуст.</i>", parse_mode="HTML", reply_markup=friends_filter_kb(mode))
        await cb.answer()
        return

    text = f"{title} ({len(fs)}):\n<i>Нажми на друга, чтобы открыть карточку</i>"
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=friends_list_kb(fs, mode))
    await cb.answer()

@router.callback_query(F.data == "friends_list")
async def friends_all(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fs = db.list_friends()
    if not fs:
        await cb.message.edit_text("👥 Пока нет друзей. Нажми «➕ Добавить»!", parse_mode="HTML", reply_markup=friends_filter_kb())
        await cb.answer()
        return
    await cb.message.edit_text(
        f"👥 <b>Все друзья</b> ({len(fs)}):\n<i>🟢 ОК · 🟡 Скоро · 🔴 Долг · 🧊 Заморожен · 💳 Заявка</i>",
        parse_mode="HTML",
        reply_markup=friends_list_kb(fs)
    )
    await cb.answer()

@router.callback_query(F.data == "claims_list")
async def claims_list(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fs = [f for f in db.list_friends() if f["pending_claim"]]
    if not fs:
        await cb.message.edit_text("📥 <b>Заявок об оплате нет.</b>", parse_mode="HTML", reply_markup=back_menu_kb())
        await cb.answer()
        return
    await cb.message.edit_text(
        "📥 <b>Заявки на подтверждение оплаты</b>\nНажми на друга, чтобы подтвердить или отклонить:",
        parse_mode="HTML",
        reply_markup=claims_list_kb(fs)
    )
    await cb.answer()

@router.callback_query(F.data.startswith("card_"))
async def card(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f:
        await cb.message.edit_text("❌ Друг не найден", reply_markup=back_menu_kb())
        await cb.answer()
        return
    await cb.message.edit_text(
        friend_card_text(f),
        parse_mode="HTML",
        reply_markup=friend_card_kb(fid, bool(f["telegram_chat_id"]), bool(f["paused"]), bool(f["pending_claim"]))
    )
    await cb.answer()

@router.callback_query(F.data.startswith("togglepause_"))
async def toggle_pause(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f:
        await cb.answer("Не найден", show_alert=True)
        return
    new_val = 0 if f["paused"] else 1
    db.update_friend(fid, paused=new_val)
    f = db.get_friend(fid)
    await cb.message.edit_text(
        friend_card_text(f),
        parse_mode="HTML",
        reply_markup=friend_card_kb(fid, bool(f["telegram_chat_id"]), bool(f["paused"]), bool(f["pending_claim"]))
    )
    await cb.answer("Разморожен" if new_val == 0 else "Заморожен")

@router.callback_query(F.data.startswith("claimok_"))
async def claim_approve(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f:
        await cb.answer("Не найден", show_alert=True)
        return
    try:
        updated = db.mark_paid(fid)
    except Exception as e:
        await cb.message.edit_text(f"Ошибка: {e}", reply_markup=back_menu_kb())
        await cb.answer()
        return
    if f["telegram_chat_id"]:
        try:
            await cb.bot.send_message(
                f["telegram_chat_id"],
                f"✅ <b>Оплата подтверждена!</b>\nСпасибо, {f['name']}!\nСледующая дата оплаты: <code>{updated['next_payment_date']}</code>",
                parse_mode="HTML",
                reply_markup=friend_menu_kb(fid)
            )
        except Exception:
            pass
    await cb.message.edit_text(
        f"✅ Оплата от <b>{f['name']}</b> подтверждена.\nНовая дата: <code>{updated['next_payment_date']}</code>",
        parse_mode="HTML",
        reply_markup=back_menu_kb()
    )
    await cb.answer("Подтверждено")

@router.callback_query(F.data.startswith("claimno_"))
async def claim_reject(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f:
        await cb.answer("Не найден", show_alert=True)
        return
    db.update_friend(fid, pending_claim=0)
    if f["telegram_chat_id"]:
        try:
            await cb.bot.send_message(
                f["telegram_chat_id"],
                "❌ <b>Заявка об оплате отклонена администратором.</b>\nЕсли ты уже перевёл деньги — напиши админу. Если нет — оплати и нажми «Я оплатил(а)» снова.",
                parse_mode="HTML",
                reply_markup=friend_menu_kb(fid)
            )
        except Exception:
            pass
    await cb.message.edit_text(f"❌ Заявка от <b>{f['name']}</b> отклонена.", parse_mode="HTML", reply_markup=back_menu_kb())
    await cb.answer("Отклонено")

@router.callback_query(F.data.startswith("pay_"))
async def paid(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    try:
        updated = db.mark_paid(fid)
        if f and f["telegram_chat_id"]:
            try:
                await cb.bot.send_message(
                    f["telegram_chat_id"],
                    f"✅ <b>Оплата принята!</b>\nСледующая дата: <code>{updated['next_payment_date']}</code>",
                    parse_mode="HTML",
                    reply_markup=friend_menu_kb(fid)
                )
            except Exception:
                pass
        await cb.message.edit_text(
            f"✅ Оплата от <b>{updated['name']}</b> записана.\nСледующая дата: <code>{updated['next_payment_date']}</code>",
            parse_mode="HTML",
            reply_markup=friend_card_kb(fid, bool(updated["telegram_chat_id"]), bool(updated["paused"]), False)
        )
    except Exception as e:
        await cb.message.edit_text(f"Ошибка: {e}", reply_markup=back_menu_kb())
    await cb.answer("Записано")

@router.callback_query(F.data.startswith("invite_"))
async def invite_friend(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f:
        await cb.answer("Не найден", show_alert=True)
        return
    me = await cb.bot.get_me()
    link = f"https://t.me/{me.username}?start=bind_{fid}"
    await cb.message.answer(
        f"🔗 <b>Персональная ссылка для {f['name']}:</b>\n\n<code>{link}</code>\n\n"
        f"Перешли её другу. Пусть откроет и нажмёт <b>Start</b> — после этого напоминания будут приходить ему в личку, а он сможет отмечать оплату сам.",
        parse_mode="HTML",
        disable_web_page_preview=True
    )
    await cb.answer()

@router.callback_query(F.data.startswith("unlink_"))
async def unlink_friend(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    db.update_friend(fid, telegram_chat_id=None)
    f = db.get_friend(fid)
    await cb.message.edit_text(
        friend_card_text(f),
        parse_mode="HTML",
        reply_markup=friend_card_kb(fid, False, bool(f["paused"]), bool(f["pending_claim"]))
    )
    await cb.answer("Telegram отвязан")

@router.callback_query(F.data.startswith("hist_"))
async def friend_hist(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    h = db.get_history(friend_id=fid, limit=15)
    f = db.get_friend(fid)
    if not h:
        text = f"📜 История <b>{f['name']}</b> пуста."
    else:
        lines = [f"• <code>{x['paid_at'][:10]}</code> — <b>{fmt_money(x['amount'])}</b>" for x in h]
        text = f"📜 <b>История оплат: {f['name']}</b>\n━━━━━━━━━━━━━━━━━━\n" + "\n".join(lines)
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=friend_card_kb(fid, bool(f["telegram_chat_id"]), bool(f["paused"]), bool(f["pending_claim"])))
    await cb.answer()

@router.callback_query(F.data == "friend_add")
async def add_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.set_state(AddFriend.name)
    await cb.message.edit_text("➕ <b>Добавление друга</b>\n\nШаг 1/5. Введи имя друга:", parse_mode="HTML")
    await cb.answer()

@router.message(AddFriend.name)
async def add_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text.strip())
    await state.set_state(AddFriend.tariff)
    await message.answer("🏷 Шаг 2/5. Какой тариф? (например: <i>1 устройство</i>). Напиши <code>-</code>, чтобы пропустить.", parse_mode="HTML")

@router.message(AddFriend.tariff)
async def add_tariff(message: Message, state: FSMContext):
    t = message.text.strip()
    await state.update_data(tariff="" if t == "-" else t)
    await state.set_state(AddFriend.amount)
    await message.answer("💰 Шаг 3/5. Ежемесячная сумма в рублях (например <code>300</code>):", parse_mode="HTML")

@router.message(AddFriend.amount)
async def add_amount(message: Message, state: FSMContext):
    try:
        amount = float(message.text.replace(",", "."))
    except ValueError:
        await message.answer("❌ Сумма должна быть числом. Попробуй снова:")
        return
    await state.update_data(amount=amount)
    await state.set_state(AddFriend.date)
    await message.answer("📅 Шаг 4/5. Когда следующая оплата?\nВведи день месяца (например <code>15</code>) или полную дату <code>ДД.ММ.ГГГГ</code>", parse_mode="HTML")

@router.message(AddFriend.date)
async def add_date(message: Message, state: FSMContext):
    try:
        d = parse_date_input(message.text)
    except ValueError as e:
        await message.answer(f"❌ {e}")
        return
    await state.update_data(date=d.isoformat())
    await state.set_state(AddFriend.reminder)
    await message.answer("⏰ Шаг 5/5. За сколько дней напоминать? (число от 0 до 30, или <code>-</code> для 3 дней)", parse_mode="HTML")

@router.message(AddFriend.reminder)
async def add_reminder(message: Message, state: FSMContext):
    txt = message.text.strip()
    if txt == "-":
        days = 3
    else:
        try:
            days = int(txt)
            if days < 0 or days > 30: raise ValueError
        except ValueError:
            await message.answer("❌ Введи число от 0 до 30, или <code>-</code> для 3:", parse_mode="HTML")
            return
    data = await state.get_data()
    fid = db.add_friend(
        name=data["name"], monthly_amount=data["amount"],
        next_payment_date=data["date"], tariff=data["tariff"], reminder_days=days,
    )
    await state.clear()
    f = db.get_friend(fid)
    await message.answer(
        "✅ <b>Друг добавлен!</b>\n\n" + friend_card_text(f) +
        "\n\n💡 Чтобы друг получал напоминания в личку — открой его карточку и нажми <b>«🔗 Ссылка другу»</b>.",
        parse_mode="HTML",
        reply_markup=friend_card_kb(fid, False, False, False)
    )

@router.callback_query(F.data.startswith("edit_"))
async def edit_menu(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    await cb.message.edit_text("✏️ <b>Редактирование</b>\nЧто изменить?", parse_mode="HTML", reply_markup=edit_friend_kb(fid))
    await cb.answer()

@router.callback_query(F.data.startswith("ef_"))
async def edit_field(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    parts = cb.data.split("_", 2)
    fid = int(parts[1])
    field = parts[2]
    await state.update_data(edit_fid=fid, edit_field=field)
    await state.set_state(EditFriend.value)
    prompts = {
        "name": "👤 Введи новое имя:",
        "tariff": "🏷 Введи новый тариф (или <code>-</code> чтобы очистить):",
        "amount": "💰 Введи новую сумму:",
        "date": "📅 Введи день месяца (15) или дату ДД.ММ.ГГГГ:",
        "reminder": "⏰ За сколько дней напоминать? (0–30):",
        "note": "📝 Введи заметку (или <code>-</code> чтобы очистить):",
    }
    await cb.message.edit_text(prompts[field], parse_mode="HTML")
    await cb.answer()

@router.message(EditFriend.value)
async def edit_value(message: Message, state: FSMContext):
    data = await state.get_data()
    fid = data["edit_fid"]
    field = data["edit_field"]
    text = message.text.strip()
    try:
        if field == "name":
            if not text: raise ValueError("Имя не может быть пустым")
            db.update_friend(fid, name=text)
        elif field == "tariff":
            db.update_friend(fid, tariff="" if text == "-" else text)
        elif field == "amount":
            db.update_friend(fid, monthly_amount=float(text.replace(",", ".")))
        elif field == "date":
            d = parse_date_input(text)
            db.update_friend(fid, next_payment_date=d.isoformat(), reminded_for_date=None, snooze_until=None)
        elif field == "reminder":
            days = int(text)
            if days < 0 or days > 30: raise ValueError("0–30")
            db.update_friend(fid, reminder_days=days)
        elif field == "note":
            db.update_friend(fid, note="" if text == "-" else text)
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}\nПопробуй ещё раз:")
        return
    await state.clear()
    f = db.get_friend(fid)
    await message.answer("✅ <b>Сохранено!</b>\n\n" + friend_card_text(f), parse_mode="HTML",
                         reply_markup=friend_card_kb(fid, bool(f["telegram_chat_id"]), bool(f["paused"]), bool(f["pending_claim"])))

@router.callback_query(F.data.startswith("del_"))
async def delete_friend(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if f:
        db.delete_friend(fid)
        await cb.message.edit_text(f"🗑 <b>{f['name']}</b> удалён из активного списка (история сохранена).", parse_mode="HTML", reply_markup=back_menu_kb())
    else:
        await cb.message.edit_text("❌ Не найден", reply_markup=back_menu_kb())
    await cb.answer()

@router.callback_query(F.data == "reports_menu")
async def reports_menu(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await cb.message.edit_text(
        "🧾 <b>Отчёты и резервные копии</b>\n\n"
        "• <b>CSV</b> — таблица для Excel (друзья, суммы, даты, история оплат)\n"
        "• <b>.db</b> — полная резервная копия базы",
        parse_mode="HTML",
        reply_markup=reports_menu_kb()
    )
    await cb.answer()

@router.callback_query(F.data == "export_csv")
async def export_csv(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fs = db.list_friends()
    hist = db.get_history(limit=500)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Раздел", "Имя", "Тариф", "Сумма", "След. оплата", "Статус", "Telegram", "Заметка"])
    for f in fs:
        w.writerow(["Друг", f["name"], f["tariff"], f["monthly_amount"], f["next_payment_date"],
                    "Заморожен" if f["paused"] else "Активен",
                    "Да" if f["telegram_chat_id"] else "Нет", f["note"]])
    w.writerow([])
    w.writerow(["Дата оплаты", "Имя", "Сумма", "Период с", "Период по"])
    for h in hist:
        w.writerow([h["paid_at"][:10], h["name"], h["amount"], h["period_start"], h["period_end"]])
    data = ("\ufeff" + buf.getvalue()).encode("utf-8")
    file = BufferedInputFile(data, filename=f"vpn_report_{date.today().isoformat()}.csv")
    await cb.message.answer_document(file, caption="📊 CSV-отчёт готов. Открой в Excel или Google Таблицах.")
    await cb.answer()

@router.callback_query(F.data == "backup_now")
async def backup(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    if not os.path.exists("vpn_payments.db"):
        await cb.message.edit_text("База ещё не создана.", reply_markup=back_menu_kb())
        await cb.answer()
        return
    file = FSInputFile("vpn_payments.db", filename=f"vpn_payments_{datetime.now():%Y-%m-%d_%H%M}.db")
    await cb.message.answer_document(file, caption="💾 Резервная копия базы данных.")
    await cb.answer()

@router.callback_query(F.data == "settings_menu")
async def settings_menu(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    paydet = db.get_setting("payment_details", "не заданы")
    hour = db.get_setting("reminder_hour", "10")
    await cb.message.edit_text(
        "⚙️ <b>Настройки</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"💳 Реквизиты: <i>{paydet}</i>\n"
        f"⏰ Час рассылки: <b>{hour}:00</b> (МСК)\n"
        f"📢 Рассылка: отправить сообщение всем друзьям",
        parse_mode="HTML",
        reply_markup=settings_menu_kb()
    )
    await cb.answer()

@router.callback_query(F.data == "set_paydet")
async def set_paydet(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.set_state(SettingsStates.paydet)
    await cb.message.edit_text(
        "💳 <b>Реквизиты оплаты</b>\n\nВведи текст, который увидят друзья (например: <code>СБП 8-999-123-45-67 Сбербанк</code>).\nНапиши <code>-</code>, чтобы очистить.",
        parse_mode="HTML"
    )
    await cb.answer()

@router.message(SettingsStates.paydet)
async def save_paydet(message: Message, state: FSMContext):
    val = "" if message.text.strip() == "-" else message.text.strip()
    db.set_setting("payment_details", val)
    await state.clear()
    await message.answer("✅ Реквизиты сохранены.", reply_markup=settings_menu_kb())

@router.callback_query(F.data == "set_hour")
async def set_hour(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.set_state(SettingsStates.hour)
    await cb.message.edit_text("⏰ Введи час ежедневной рассылки по Москве (число от 0 до 23):", parse_mode="HTML")
    await cb.answer()

@router.message(SettingsStates.hour)
async def save_hour(message: Message, state: FSMContext):
    try:
        h = int(message.text.strip())
        if not (0 <= h <= 23): raise ValueError
    except ValueError:
        await message.answer("❌ Введи число от 0 до 23:")
        return
    db.set_setting("reminder_hour", str(h))
    await state.clear()
    await message.answer(f"✅ Время рассылки установлено: <b>{h}:00</b> (МСК).", parse_mode="HTML", reply_markup=settings_menu_kb())

@router.callback_query(F.data == "broadcast")
async def broadcast_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.set_state(SettingsStates.broadcast)
    await cb.message.edit_text("📢 <b>Рассылка</b>\n\nВведи сообщение — оно уйдёт всем подключённым друзьям.", parse_mode="HTML")
    await cb.answer()

@router.message(SettingsStates.broadcast)
async def broadcast_send(message: Message, state: FSMContext):
    text = message.text.strip()
    await state.clear()
    fs = [f for f in db.list_friends() if f["telegram_chat_id"]]
    sent, failed = 0, 0
    for f in fs:
        try:
            await message.bot.send_message(f["telegram_chat_id"], f"📢 <b>Сообщение от админа:</b>\n\n{text}", parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
    await message.answer(f"📢 Рассылка завершена.\n✅ Доставлено: <b>{sent}</b>\n❌ Не доставлено: <b>{failed}</b>", parse_mode="HTML", reply_markup=back_menu_kb())

# --- Сторона друга ---

@router.callback_query(F.data.startswith("fpaid_"))
async def friend_paid_claim(cb: CallbackQuery):
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f or f["telegram_chat_id"] != cb.from_user.id:
        await cb.answer("Это не твоя кнопка", show_alert=True)
        return
    if f["pending_claim"]:
        await cb.answer("Заявка уже отправлена, ждём подтверждения ⏳", show_alert=True)
        return
    db.update_friend(fid, pending_claim=1)
    owner = db.get_owner()
    if owner:
        try:
            await cb.bot.send_message(
                owner,
                f"💳 <b>{f['name']}</b> нажал(а) «Я оплатил(а)»!\nСумма: <b>{fmt_money(f['monthly_amount'])}</b>\nДата: <code>{f['next_payment_date']}</code>\n\nПодтвердить оплату?",
                parse_mode="HTML",
                reply_markup=confirm_pay_kb(fid)
            )
        except Exception:
            pass
    await cb.message.edit_text(
        friend_cabinet_text(f) + "\n\n✅ Заявка отправлена админу. Ждём подтверждения!",
        parse_mode="HTML",
        reply_markup=friend_menu_kb(fid)
    )
    await cb.answer("Заявка отправлена ✅")

@router.callback_query(F.data.startswith("freq_"))
async def friend_req(cb: CallbackQuery):
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f or f["telegram_chat_id"] != cb.from_user.id:
        await cb.answer("Не твоя кнопка", show_alert=True)
        return
    paydet = db.get_setting("payment_details", "")
    text = f"💳 <b>Реквизиты для оплаты:</b>\n\n<code>{paydet}</code>" if paydet else "💳 Реквизиты пока не указаны. Спроси у администратора."
    await cb.message.answer(text, parse_mode="HTML")
    await cb.answer()

@router.callback_query(F.data.startswith("fhist_"))
async def friend_hist(cb: CallbackQuery):
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f or f["telegram_chat_id"] != cb.from_user.id:
        await cb.answer("Не твоя кнопка", show_alert=True)
        return
    h = db.get_history(friend_id=fid, limit=12)
    if not h:
        text = "📜 У тебя пока нет записей об оплатах."
    else:
        lines = [f"• <code>{x['paid_at'][:10]}</code> — <b>{fmt_money(x['amount'])}</b>" for x in h]
        text = "📜 <b>Твои оплаты:</b>\n" + "\n".join(lines)
    await cb.message.answer(text, parse_mode="HTML")
    await cb.answer()

@router.callback_query(F.data.startswith("fsnooze_"))
async def friend_snooze(cb: CallbackQuery):
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f or f["telegram_chat_id"] != cb.from_user.id:
        await cb.answer("Не твоя кнопка", show_alert=True)
        return
    tomorrow = (date.today() + relativedelta(days=1)).isoformat()
    db.update_friend(fid, snooze_until=tomorrow, reminded_for_date=f["next_payment_date"])
    await cb.answer("Ок, напомню завтра ⏰", show_alert=True)
