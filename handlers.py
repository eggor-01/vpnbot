from aiogram import Router, F
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery, FSInputFile
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from datetime import date, datetime
from dateutil.relativedelta import relativedelta
import os

import database as db
from keyboards import main_menu, friends_kb, friend_card_kb, edit_friend_kb

router = Router()

class AddFriend(StatesGroup):
    name = State()
    tariff = State()
    amount = State()
    date = State()
    reminder = State()

class EditFriend(StatesGroup):
    value = State()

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

@router.message(CommandStart())
async def cmd_start(message: Message):
    db.set_owner(message.chat.id)
    await message.answer("Привет! Помогу вести учёт оплат за VPN.\nВыбери действие:", reply_markup=main_menu())

@router.callback_query(F.data == "main_menu")
async def back(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.message.edit_text("Главное меню:", reply_markup=main_menu())
    await cb.answer()

@router.callback_query(F.data == "friends_list")
async def friends(cb: CallbackQuery):
    fs = db.list_friends()
    if not fs:
        await cb.message.edit_text("Пока нет друзей. Добавь первого!", reply_markup=main_menu())
        return
    text = "👥 Друзья:\n"
    for f in fs:
        line = f"• {f['name']}"
        if f["tariff"]: line += f" [{f['tariff']}]"
        line += f" — {f['monthly_amount']}₽ (след. {f['next_payment_date']})"
        text += line + "\n"
    await cb.message.edit_text(text, reply_markup=friends_kb(fs))
    await cb.answer()

@router.callback_query(F.data.startswith("card_"))
async def card(cb: CallbackQuery):
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f:
        await cb.message.edit_text("Друг не найден", reply_markup=main_menu())
        return
    text = (
        f"👤 {f['name']}\n"
        f"Тариф: {f['tariff'] or '—'}\n"
        f"Сумма: {f['monthly_amount']} ₽\n"
        f"След. оплата: {f['next_payment_date']}\n"
        f"Напоминание за: {f['reminder_days']} дн.\n"
        f"Chat ID: {f['telegram_chat_id'] or '—'}\n"
        f"Заметка: {f['note'] or '—'}"
    )
    await cb.message.edit_text(text, reply_markup=friend_card_kb(fid))
    await cb.answer()

@router.callback_query(F.data.startswith("pay_"))
async def paid(cb: CallbackQuery):
    fid = int(cb.data.split("_")[1])
    try:
        f = db.mark_paid(fid)
        await cb.message.edit_text(
            f"✅ Оплата от {f['name']} записана.\nСледующая дата: {f['next_payment_date']}",
            reply_markup=main_menu())
    except Exception as e:
        await cb.message.edit_text(f"Ошибка: {e}", reply_markup=main_menu())
    await cb.answer()

@router.callback_query(F.data.startswith("hist_"))
async def friend_hist(cb: CallbackQuery):
    fid = int(cb.data.split("_")[1])
    h = db.get_history(friend_id=fid, limit=10)
    f = db.get_friend(fid)
    if not h:
        text = f"История {f['name']} пуста."
    else:
        text = f"📜 История {f['name']}:\n" + "\n".join(f"{x['amount']} ₽ — {x['paid_at'][:10]}" for x in h)
    await cb.message.edit_text(text, reply_markup=friend_card_kb(fid))
    await cb.answer()

@router.callback_query(F.data == "history")
async def hist(cb: CallbackQuery):
    h = db.get_history(limit=15)
    if not h:
        await cb.message.edit_text("История пуста.", reply_markup=main_menu())
        return
    text = "📜 Последние оплаты:\n" + "\n".join(f"{x['name']} — {x['amount']} ₽ ({x['paid_at'][:10]})" for x in h)
    await cb.message.edit_text(text, reply_markup=main_menu())
    await cb.answer()

@router.callback_query(F.data == "stats")
async def stats(cb: CallbackQuery):
    fs = db.list_friends()
    total = sum(f["monthly_amount"] for f in fs)
    text = f"📊 Статистика:\n\nДрузей: {len(fs)}\nСумма в месяц: {total} ₽\nВ год: {total * 12} ₽"
    await cb.message.edit_text(text, reply_markup=main_menu())
    await cb.answer()

@router.callback_query(F.data == "friend_add")
async def add_start(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AddFriend.name)
    await cb.message.edit_text("Введи имя друга:")
    await cb.answer()

@router.message(AddFriend.name)
async def add_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text.strip())
    await state.set_state(AddFriend.tariff)
    await message.answer("Какой тариф? (например: 1 устройство). Можно пропустить — напиши '-'")

@router.message(AddFriend.tariff)
async def add_tariff(message: Message, state: FSMContext):
    t = message.text.strip()
    await state.update_data(tariff="" if t == "-" else t)
    await state.set_state(AddFriend.amount)
    await message.answer("Ежемесячная сумма в рублях (например 300):")

@router.message(AddFriend.amount)
async def add_amount(message: Message, state: FSMContext):
    try:
        amount = float(message.text.replace(",", "."))
    except ValueError:
        await message.answer("Сумма должна быть числом. Попробуй снова:")
        return
    await state.update_data(amount=amount)
    await state.set_state(AddFriend.date)
    await message.answer("Когда следующая оплата?\nВведи день месяца (например 15) или дату ДД.ММ.ГГГГ")

@router.message(AddFriend.date)
async def add_date(message: Message, state: FSMContext):
    try:
        d = parse_date_input(message.text)
    except ValueError as e:
        await message.answer(str(e))
        return
    await state.update_data(date=d.isoformat())
    await state.set_state(AddFriend.reminder)
    await message.answer("За сколько дней напоминать? (по умолчанию 3 — напиши число или '-' для 3):")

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
            await message.answer("Введи число от 0 до 30, или '-' для 3:")
            return
    data = await state.get_data()
    db.add_friend(
        name=data["name"], monthly_amount=data["amount"],
        next_payment_date=data["date"], tariff=data["tariff"], reminder_days=days,
    )
    await state.clear()
    await message.answer(
        f"✅ {data['name']} добавлен.\nТариф: {data['tariff'] or '—'}\n"
        f"Сумма: {data['amount']} ₽\nСлед. оплата: {data['date']}\nНапоминание за {days} дн.",
        reply_markup=main_menu())

@router.callback_query(F.data.startswith("edit_"))
async def edit_menu(cb: CallbackQuery):
    fid = int(cb.data.split("_")[1])
    await cb.message.edit_text("Что изменить?", reply_markup=edit_friend_kb(fid))
    await cb.answer()

@router.callback_query(F.data.startswith("ef_"))
async def edit_field(cb: CallbackQuery, state: FSMContext):
    parts = cb.data.split("_", 2)
    fid = int(parts[1])
    field = parts[2]
    await state.update_data(edit_fid=fid, edit_field=field)
    await state.set_state(EditFriend.value)
    prompts = {
        "name": "Введи новое имя:",
        "tariff": "Введи новый тариф (или '-' чтобы очистить):",
        "amount": "Введи новую сумму:",
        "date": "Введи день месяца (15) или дату ДД.ММ.ГГГГ:",
        "reminder": "За сколько дней напоминать? (число от 0 до 30):",
        "chat": "Введи Telegram chat_id (или '-' чтобы очистить):",
        "note": "Введи заметку (или '-' чтобы очистить):",
    }
    await cb.message.edit_text(prompts[field])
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
            db.update_friend(fid, next_payment_date=d.isoformat(), reminded_for_date=None)
        elif field == "reminder":
            days = int(text)
            if days < 0 or days > 30: raise ValueError
            db.update_friend(fid, reminder_days=days)
        elif field == "chat":
            db.update_friend(fid, telegram_chat_id=None if text == "-" else int(text))
        elif field == "note":
            db.update_friend(fid, note="" if text == "-" else text)
    except Exception as e:
        await message.answer(f"Ошибка: {e}\nПопробуй ещё раз:")
        return
    await state.clear()
    f = db.get_friend(fid)
    out = (
        f"✅ Сохранено.\n\n👤 {f['name']}\n"
        f"Тариф: {f['tariff'] or '—'}\n"
        f"Сумма: {f['monthly_amount']} ₽\n"
        f"След. оплата: {f['next_payment_date']}\n"
        f"Напоминание за: {f['reminder_days']} дн.\n"
        f"Chat ID: {f['telegram_chat_id'] or '—'}\n"
        f"Заметка: {f['note'] or '—'}"
    )
    await message.answer(out, reply_markup=friend_card_kb(fid))

@router.callback_query(F.data.startswith("del_"))
async def delete_friend(cb: CallbackQuery):
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if f:
        db.delete_friend(fid)
        await cb.message.edit_text(f"🗑 {f['name']} удалён.", reply_markup=main_menu())
    else:
        await cb.message.edit_text("Не найден", reply_markup=main_menu())
    await cb.answer()

@router.callback_query(F.data == "backup_now")
async def backup(cb: CallbackQuery):
    if not os.path.exists("vpn_payments.db"):
        await cb.message.edit_text("База ещё не создана — добавь хотя бы одного друга.", reply_markup=main_menu())
        await cb.answer()
        return
    file = FSInputFile("vpn_payments.db", filename=f"vpn_payments_{datetime.now():%Y-%m-%d_%H%M}.db")
    await cb.message.answer_document(file, caption="💾 Копия базы данных.\nСохрани файл в «Избранное» или на флешку.")
    await cb.message.edit_text("✅ Файл с базой отправлен выше в чат.", reply_markup=main_menu())
    await cb.answer()
