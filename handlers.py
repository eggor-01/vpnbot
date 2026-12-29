import os
import io
import csv
import json
import html
from datetime import date, datetime
from dateutil.relativedelta import relativedelta
from aiogram import Router, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, FSInputFile, BufferedInputFile, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

import database as db
from keyboards import (
    main_menu, back_menu_kb, friends_kb, friend_card_kb, delete_confirm_kb,
    edit_friend_kb, cycle_select_kb, presets_select_kb, claims_list_kb,
    claim_notify_kb, reports_menu_kb, settings_menu_kb, presets_manage_kb,
    friend_menu_kb, friend_snooze_kb, friend_skip_kb, friend_reminder_kb,
    reply_to_friend_kb, status_icon, get_presets
)

router = Router()

class AddFriend(StatesGroup):
    name = State()
    tariff = State()
    amount = State()
    cycle = State()
    date = State()
    reminder = State()

class EditFriend(StatesGroup):
    value = State()

class SettingsStates(StatesGroup):
    paydet = State()
    rules = State()
    hour = State()
    bhour = State()
    broadcast = State()
    preset_name = State()
    preset_amount = State()
    preset_months = State()

class AdminPayAction(StatesGroup):
    amount = State()
    note = State()

class ClaimAction(StatesGroup):
    reject_reason = State()
    custom_amount = State()

class FriendClaim(StatesGroup):
    waiting_proof = State()

class FriendSupport(StatesGroup):
    message = State()

class AdminReply(StatesGroup):
    message = State()

class SearchState(StatesGroup):
    query = State()

def esc(s):
    return html.escape(str(s or ""))

def fmt_money(x):
    x = float(x)
    return f"{int(x)} ₽" if x.is_integer() else f"{x:.2f} ₽"

def progress_bar(pct, length=10):
    pct = max(0, min(100, int(pct)))
    filled = round(pct * length / 100)
    return "▓" * filled + "░" * (length - filled)

def get_progress(f):
    if f.get("paused"):
        return "🧊 Заморожено", "Остановлено"
    d_next = date.fromisoformat(f["next_payment_date"])
    cm = f.get("cycle_months") or 1
    cd = f.get("cycle_days") or 0
    period_end = d_next
    period_start = period_end - (relativedelta(days=cd) if cd > 0 else relativedelta(months=cm))
    total_days = max(1, (period_end - period_start).days)
    elapsed = (date.today() - period_start).days
    pct = int(100 * elapsed / total_days)
    pct_clamped = max(0, min(100, pct))
    bar = progress_bar(pct_clamped)
    left = (period_end - date.today()).days
    if left < 0:
        status = f"🔴 Просрочено на {abs(left)} дн."
    elif left == 0:
        status = "🟡 Сегодня день оплаты!"
    elif left == 1:
        status = "🟡 Остался 1 день"
    elif left <= 7:
        status = f"🟡 Осталось {left} дн."
    else:
        status = f"🟢 Осталось {left} дн."
    return f"<code>{bar}</code> {pct_clamped}%", status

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

def cycle_label(f):
    cd = f.get("cycle_days") or 0
    cm = f.get("cycle_months") or 1
    return f"{cd} дн." if cd > 0 else f"{cm} мес."

def friend_card_text(f):
    bar, status = get_progress(f)
    claim = "\n💳 <b>Есть неподтверждённая заявка об оплате!</b>" if f["pending_claim"] else ""
    pause = f"\n🧊 Причина заморозки: <i>{esc(f['paused_reason'])}</i>" if (f["paused"] and f["paused_reason"]) else ""
    uname = f" (@{esc(f['username'])})" if f.get("username") else ""
    return (
        f"👤 <b>{esc(f['name'])}</b>{uname}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🏷 Тариф: <b>{esc(f['tariff']) or '—'}</b>\n"
        f"💰 Сумма: <b>{fmt_money(f['monthly_amount'])}</b> · цикл: <b>{cycle_label(f)}</b>\n"
        f"📅 След. оплата: <code>{f['next_payment_date']}</code>\n"
        f"📈 Прогресс: {bar}\n"
        f"⏳ Статус: <b>{status}</b>\n"
        f"🔔 Напоминание: за <b>{f['reminder_days']} дн.</b>\n"
        f"📱 Telegram: {'подключён ✅' if f['telegram_chat_id'] else 'не подключён'}\n"
        f"📝 Заметка: <i>{esc(f['note']) or '—'}</i>"
        f"{pause}{claim}"
    )

def friend_cabinet_text(f):
    bar, status = get_progress(f)
    claim = "\n\n⏳ <i>Заявка об оплате отправлена админу. Ждём подтверждения...</i>" if f["pending_claim"] else ""
    bell = "включены 🔔" if f.get("notify_enabled", 1) else "выключены 🔕"
    return (
        f"👋 Привет, <b>{esc(f['name'])}</b>!\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🏷 Тариф: <b>{esc(f['tariff']) or '—'}</b>\n"
        f"💰 Сумма оплаты: <b>{fmt_money(f['monthly_amount'])}</b> (цикл: {cycle_label(f)})\n"
        f"📅 Дата следующей оплаты: <code>{f['next_payment_date']}</code>\n"
        f"📈 Прогресс: {bar}\n"
        f"⏳ Статус: <b>{status}</b>\n"
        f"🔔 Напоминания: <b>{bell}</b>"
        f"{claim}"
    )

def friend_display_name(user):
    if user.username:
        return f"@{user.username}"
    return f"{user.first_name or 'Друг'} (ID: {user.id})"

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    owner = db.get_owner()
    if owner is None:
        db.set_owner(message.chat.id)
        await message.answer(
            "👋 Привет! Ты назначен <b>администратором</b> бота.\n"
            "Настроим всё в пару кликов — открой <b>⚙️ Настройки</b> и добавь реквизиты.",
            parse_mode="HTML", reply_markup=main_menu())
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
        db.update_friend(fid, telegram_chat_id=message.chat.id, username=message.from_user.username or "",
                         reminded_for_date=None, snooze_until=None)
        f = db.get_friend(fid)
        paydet = db.get_setting("payment_details", "")
        extra = f"\n\n💳 <b>Реквизиты:</b>\n<code>{esc(paydet)}</code>" if paydet else ""
        await message.answer(
            friend_cabinet_text(f) + extra + "\n\nКогда оплатишь — жми <b>«💳 Я оплатил(а)»</b> 👇",
            parse_mode="HTML",
            reply_markup=friend_menu_kb(fid, bool(f.get("notify_enabled", 1)))
        )
        return

    if message.chat.id == owner:
        st = db.get_stats()
        await message.answer(
            "🏠 <b>Главное меню</b>\nВыбери раздел:",
            parse_mode="HTML",
            reply_markup=main_menu(st["claims"], st["overdue_cnt"])
        )
        return

    f = db.get_friend_by_chat_id(message.chat.id)
    if f:
        await message.answer(friend_cabinet_text(f), parse_mode="HTML",
                             reply_markup=friend_menu_kb(f["id"], bool(f.get("notify_enabled", 1))))
    else:
        await message.answer("👋 Привет! Чтобы получать напоминания, перейди по персональной ссылке от администратора.")

@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext):
    await cmd_start(message, state)

@router.message(Command("status"))
async def cmd_status(message: Message):
    owner = db.get_owner()
    if message.chat.id == owner:
        st = db.get_stats()
        await message.answer(
            f"📊 <b>Сводка:</b>\n"
            f"👥 Друзей: <b>{st['total_friends']}</b> (активных {st['active_friends']})\n"
            f"💰 Доход/мес: <b>{fmt_money(st['total_month'])}</b>\n"
            f"🔴 Долги: <b>{st['overdue_cnt']}</b> ({fmt_money(st['overdue_sum'])})",
            parse_mode="HTML")
    else:
        f = db.get_friend_by_chat_id(message.chat.id)
        if f:
            await message.answer(friend_cabinet_text(f), parse_mode="HTML",
                                 reply_markup=friend_menu_kb(f["id"], bool(f.get("notify_enabled", 1))))
        else:
            await message.answer("Ты ещё не привязан к сервису.")

@router.message(Command("help"))
async def cmd_help(message: Message):
    owner = db.get_owner()
    if message.chat.id == owner:
        await message.answer(
            "ℹ️ <b>Команды админа:</b>\n"
            "/start или /menu — главное меню\n"
            "/status — быстрая сводка\n"
            "Можно просто отправить файл <code>vpn_payments.db</code> в чат бота — он восстановит базу.",
            parse_mode="HTML")
    else:
        await message.answer(
            "ℹ️ <b>Помощь:</b>\n"
            "/start или /menu — твой личный кабинет\n"
            "Чтобы сообщить об оплате — нажми «💳 Я оплатил(а)» в кабинете.",
            parse_mode="HTML")

# --- АДМИН: меню и панель ---

@router.callback_query(F.data == "noop")
async def noop(cb: CallbackQuery):
    await cb.answer()

@router.callback_query(F.data == "main_menu")
async def back(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.clear()
    st = db.get_stats()
    await cb.message.edit_text("🏠 <b>Главное меню</b>\nВыбери раздел:", parse_mode="HTML",
                               reply_markup=main_menu(st["claims"], st["overdue_cnt"]))
    await cb.answer()

@router.callback_query(F.data == "dashboard")
async def dashboard(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    st = db.get_stats()
    acts = db.get_activity(5)
    act_lines = "\n".join(f"• {esc(a['text'])}" for a in acts) if acts else "<i>пока пусто</i>"
    text = (
        "📊 <b>Панель управления</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"👥 Друзей: <b>{st['total_friends']}</b> (активных <b>{st['active_friends']}</b>, заморожено <b>{st['paused']}</b>)\n"
        f"📱 Подключили TG: <b>{st['linked']}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"💰 Ожидается в месяц: <b>{fmt_money(st['total_month'])}</b>\n"
        f"📈 Прогноз на год: <b>{fmt_money(st['total_month'] * 12)}</b>\n"
        f"💵 Собрано за всё время: <b>{fmt_money(st['total_collected'])}</b> (платежей: {st['payments_cnt']})\n"
        f"🗓 Собрано за этот месяц: <b>{fmt_money(st['month_collected'])}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🔴 Просрочено: <b>{st['overdue_cnt']}</b> на <b>{fmt_money(st['overdue_sum'])}</b>\n"
        f"🟡 Скоро оплата: <b>{st['soon_cnt']}</b>\n"
        f"💳 Ждут подтверждения: <b>{st['claims']}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🕒 <b>Последние события:</b>\n{act_lines}"
    )
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=back_menu_kb())
    await cb.answer()

# --- АДМИН: список друзей, фильтры, пагинация, поиск ---

def get_filtered_friends(mode):
    fs = db.list_friends()
    today = date.today()
    if mode == "ok":
        return [f for f in fs if not f["paused"] and (date.fromisoformat(f["next_payment_date"]) - today).days > f["reminder_days"]]
    if mode == "soon":
        return [f for f in fs if not f["paused"] and 0 <= (date.fromisoformat(f["next_payment_date"]) - today).days <= f["reminder_days"]]
    if mode == "over":
        return [f for f in fs if not f["paused"] and (date.fromisoformat(f["next_payment_date"]) - today).days < 0]
    if mode == "claims":
        return [f for f in fs if f["pending_claim"]]
    if mode == "paused":
        return [f for f in fs if f["paused"]]
    return fs

@router.callback_query(F.data.startswith("fil_"))
async def friends_filtered(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    parts = cb.data.split("_")
    mode = parts[1]
    page = int(parts[2]) if len(parts) > 2 else 0
    fs = get_filtered_friends(mode)
    per_page = 6
    total_pages = max(1, (len(fs) + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    chunk = fs[page * per_page:(page + 1) * per_page]
    titles = {
        "all": "👥 <b>Все друзья</b>",
        "ok": "🟢 <b>Всё в порядке</b>",
        "soon": "🟡 <b>Скоро оплата</b>",
        "over": "🔴 <b>Должники</b>",
        "claims": "💳 <b>Заявки на оплату</b>",
        "paused": "🧊 <b>Замороженные</b>",
    }
    title = titles.get(mode, titles["all"])
    if not fs:
        text = f"{title}\n\n<i>Список пуст.</i>"
    else:
        text = (f"{title} ({len(fs)}):\n"
                f"<i>🟢 ОК · 🟡 Скоро · 🔴 Долг · 🧊 Пауза · 💳 Заявка</i>\n"
                f"Нажми на друга, чтобы открыть карточку:")
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=friends_kb(chunk, mode, page, total_pages))
    await cb.answer()

@router.callback_query(F.data == "search_start")
async def search_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.set_state(SearchState.query)
    await cb.message.edit_text("🔍 <b>Поиск друга</b>\n\nВведи часть имени, тарифа, заметки или Telegram ID:", parse_mode="HTML")
    await cb.answer()

@router.message(SearchState.query)
async def search_do(message: Message, state: FSMContext):
    query = message.text.strip()
    await state.clear()
    fs = db.search_friends(query)
    if not fs:
        await message.answer(f"🔍 По запросу «<b>{esc(query)}</b>» ничего не найдено.", parse_mode="HTML",
                             reply_markup=back_menu_kb())
        return
    total_pages = max(1, (len(fs) + 5) // 6)
    chunk = fs[:6]
    await message.answer(
        f"🔍 Найдено по запросу «<b>{esc(query)}</b>»: <b>{len(fs)}</b>",
        parse_mode="HTML",
        reply_markup=friends_kb(chunk, "all", 0, total_pages))

# --- АДМИН: карточка друга и действия ---

@router.callback_query(F.data.startswith("card_"))
async def card(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.clear()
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

@router.callback_query(F.data.startswith("nudge_"))
async def nudge_friend(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f:
        await cb.answer("Не найден", show_alert=True)
        return
    if not f["telegram_chat_id"]:
        await cb.answer("У друга не подключён Telegram", show_alert=True)
        return
    try:
        msg = (
            f"🔔 <b>Напоминание от администратора</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 {esc(f['name'])}\n"
            f"💰 Сумма: <b>{fmt_money(f['monthly_amount'])}</b>\n"
            f"📅 Дата: <code>{f['next_payment_date']}</code>"
        )
        await cb.bot.send_message(f["telegram_chat_id"], msg, parse_mode="HTML", reply_markup=friend_reminder_kb(fid))
        await cb.answer("Напоминание отправлено другу ✅", show_alert=True)
    except Exception:
        await cb.answer("Не смог отправить (друг заблокировал бота?)", show_alert=True)

@router.callback_query(F.data.startswith("pause_"))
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
    db.update_friend(fid, paused=new_val, paused_reason="Заморожен админом" if new_val else "")
    f = db.get_friend(fid)
    await cb.message.edit_text(
        friend_card_text(f), parse_mode="HTML",
        reply_markup=friend_card_kb(fid, bool(f["telegram_chat_id"]), bool(f["paused"]), bool(f["pending_claim"])))
    await cb.answer("Разморожен" if new_val == 0 else "Заморожен 🧊")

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
        f"🔗 <b>Персональная ссылка для {esc(f['name'])}:</b>\n\n<code>{link}</code>\n\n"
        f"Перешли её другу. После нажатия <b>Start</b> напоминания и реквизиты будут доступны ему в личном кабинете.",
        parse_mode="HTML", disable_web_page_preview=True)
    await cb.answer()

@router.callback_query(F.data.startswith("unlink_"))
async def unlink_friend(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    db.update_friend(fid, telegram_chat_id=None, username="")
    f = db.get_friend(fid)
    await cb.message.edit_text(friend_card_text(f), parse_mode="HTML",
                               reply_markup=friend_card_kb(fid, False, bool(f["paused"]), bool(f["pending_claim"])))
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
        text = f"📜 История <b>{esc(f['name'])}</b> пуста."
    else:
        lines = []
        for x in h:
            extra = f" · <i>{esc(x['note'])}</i>" if x.get("note") else ""
            lines.append(f"• <code>{x['paid_at'][:10]}</code> — <b>{fmt_money(x['amount'])}</b>{extra}")
        text = f"📜 <b>История оплат: {esc(f['name'])}</b>\n━━━━━━━━━━━━━━━━━━━━\n" + "\n".join(lines)
    await cb.message.edit_text(text, parse_mode="HTML",
                               reply_markup=friend_card_kb(fid, bool(f["telegram_chat_id"]), bool(f["paused"]), bool(f["pending_claim"])))
    await cb.answer()

@router.callback_query(F.data.startswith("del_"))
async def delete_friend_start(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    if cb.data.startswith("delok_"):
        return
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f:
        await cb.answer("Не найден", show_alert=True)
        return
    await cb.message.edit_text(
        f"🗑 <b>Удалить друга {esc(f['name'])}?</b>\n\n"
        f"Друг пропадёт из активного списка и перестанет получать напоминания. История оплат сохранится в базе.",
        parse_mode="HTML", reply_markup=delete_confirm_kb(fid))
    await cb.answer()

@router.callback_query(F.data.startswith("delok_"))
async def delete_friend_confirm(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if f:
        db.delete_friend(fid)
        await cb.message.edit_text(f"🗑 <b>{esc(f['name'])}</b> удалён.", parse_mode="HTML", reply_markup=back_menu_kb())
    else:
        await cb.message.edit_text("❌ Не найден", reply_markup=back_menu_kb())
    await cb.answer()

# --- АДМИН: добавление и редактирование ---

@router.callback_query(F.data == "add_start")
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
    await message.answer(
        "🏷 Шаг 2/5. Выбери готовый тариф кнопкой ниже или введи вручную:",
        parse_mode="HTML",
        reply_markup=presets_select_kb("addpreset"))

@router.callback_query(F.data.startswith("addpreset_"), AddFriend.tariff)
async def add_preset_click(cb: CallbackQuery, state: FSMContext):
    idx = int(cb.data.split("_")[1])
    presets = get_presets()
    if idx < 0 or idx >= len(presets):
        await cb.answer("Тариф не найден", show_alert=True)
        return
    p = presets[idx]
    await state.update_data(
        tariff=p.get("name", ""),
        amount=float(p.get("amount", 0)),
        cycle_months=int(p.get("months", 1)),
        cycle_days=int(p.get("days", 0))
    )
    await state.set_state(AddFriend.date)
    await cb.message.edit_text(
        f"🏷 Выбран тариф: <b>{esc(p.get('name'))}</b> — <b>{fmt_money(p.get('amount', 0))}</b>\n\n"
        f"📅 Шаг 4/5. Когда следующая оплата?\nВведи день месяца (например <code>15</code>) или дату <code>ДД.ММ.ГГГГ</code>:",
        parse_mode="HTML")
    await cb.answer()

@router.callback_query(F.data == "add_custom_tariff", AddFriend.tariff)
async def add_custom_tariff(cb: CallbackQuery, state: FSMContext):
    await cb.message.edit_text("🏷 Введи название тарифа (например <i>1 устройство</i>):", parse_mode="HTML")
    await cb.answer()

@router.message(AddFriend.tariff)
async def add_tariff_text(message: Message, state: FSMContext):
    t = message.text.strip()
    await state.update_data(tariff="" if t == "-" else t)
    await state.set_state(AddFriend.amount)
    await message.answer("💰 Шаг 3/5. Ежемесячная сумма в рублях (например <code>300</code>):", parse_mode="HTML")

@router.message(AddFriend.amount)
async def add_amount(message: Message, state: FSMContext):
    try:
        amount = float(message.text.replace(",", "."))
        if amount < 0: raise ValueError
    except ValueError:
        await message.answer("❌ Сумма должна быть положительным числом. Попробуй снова:")
        return
    await state.update_data(amount=amount)
    await state.set_state(AddFriend.cycle)
    await message.answer(
        "🔄 Шаг 3.5/5. Выбери цикл списания или введи количество дней числом:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="1 месяц", callback_data="addcycle_1_0"),
             InlineKeyboardButton(text="3 месяца", callback_data="addcycle_3_0"),
             InlineKeyboardButton(text="12 месяцев", callback_data="addcycle_12_0")],
        ]))

@router.callback_query(F.data.startswith("addcycle_"), AddFriend.cycle)
async def add_cycle_btn(cb: CallbackQuery, state: FSMContext):
    parts = cb.data.split("_")
    cm, cd = int(parts[1]), int(parts[2])
    await state.update_data(cycle_months=cm, cycle_days=cd)
    await state.set_state(AddFriend.date)
    await cb.message.edit_text("📅 Шаг 4/5. Когда следующая оплата?\nВведи день месяца (например <code>15</code>) или дату <code>ДД.ММ.ГГГГ</code>:", parse_mode="HTML")
    await cb.answer()

@router.message(AddFriend.cycle)
async def add_cycle_days(message: Message, state: FSMContext):
    try:
        days = int(message.text.strip())
        if days <= 0 or days > 3650: raise ValueError
    except ValueError:
        await message.answer("❌ Введи число дней от 1 до 3650, или нажми кнопку выше:")
        return
    await state.update_data(cycle_months=0, cycle_days=days)
    await state.set_state(AddFriend.date)
    await message.answer("📅 Шаг 4/5. Когда следующая оплата?\nВведи день месяца (например <code>15</code>) или дату <code>ДД.ММ.ГГГГ</code>:", parse_mode="HTML")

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
        next_payment_date=data["date"], tariff=data.get("tariff", ""),
        reminder_days=days, cycle_months=data.get("cycle_months", 1),
        cycle_days=data.get("cycle_days", 0)
    )
    await state.clear()
    f = db.get_friend(fid)
    await message.answer(
        "✅ <b>Друг добавлен!</b>\n\n" + friend_card_text(f) +
        "\n\n💡 Нажми <b>«🔗 Ссылка другу»</b>, чтобы подключить его к напоминаниям в личке.",
        parse_mode="HTML",
        reply_markup=friend_card_kb(fid, False, False, False))

@router.callback_query(F.data.startswith("edit_"))
async def edit_menu(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.clear()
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
    if field == "cycle":
        await cb.message.edit_text("🔄 Выбери цикл оплаты:", parse_mode="HTML", reply_markup=cycle_select_kb(fid))
        await cb.answer()
        return
    if field in ("tariff", "tariff_custom"):
        if field == "tariff":
            await cb.message.edit_text("🏷 Выбери новый тариф кнопкой или введи вручную:", parse_mode="HTML",
                                       reply_markup=presets_select_kb("etariff", fid))
            await cb.answer()
            return
        await state.update_data(edit_fid=fid, edit_field="tariff")
        await state.set_state(EditFriend.value)
        await cb.message.edit_text("🏷 Введи название тарифа (или <code>-</code> чтобы очистить):", parse_mode="HTML")
        await cb.answer()
        return
    await state.update_data(edit_fid=fid, edit_field=field)
    await state.set_state(EditFriend.value)
    prompts = {
        "name": "👤 Введи новое имя:",
        "amount": "💰 Введи новую сумму:",
        "date": "📅 Введи день месяца (15) или дату ДД.ММ.ГГГГ:",
        "reminder": "⏰ За сколько дней напоминать? (0–30):",
        "note": "📝 Введи заметку (или <code>-</code> чтобы очистить):",
    }
    await cb.message.edit_text(prompts.get(field, "Введи новое значение:"), parse_mode="HTML")
    await cb.answer()

@router.callback_query(F.data.startswith("etariff_"))
async def edit_tariff_preset(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    parts = cb.data.split("_")
    fid, idx = int(parts[1]), int(parts[2])
    presets = get_presets()
    if 0 <= idx < len(presets):
        p = presets[idx]
        db.update_friend(fid, tariff=p.get("name", ""), monthly_amount=float(p.get("amount", 0)),
                         cycle_months=int(p.get("months", 1)), cycle_days=int(p.get("days", 0)))
    f = db.get_friend(fid)
    await cb.message.edit_text("✅ Тариф обновлён.\n\n" + friend_card_text(f), parse_mode="HTML",
                               reply_markup=friend_card_kb(fid, bool(f["telegram_chat_id"]), bool(f["paused"]), bool(f["pending_claim"])))
    await cb.answer()

@router.callback_query(F.data.startswith("ecycle_"))
async def edit_cycle_click(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    parts = cb.data.split("_")
    fid, cm, cd = int(parts[1]), int(parts[2]), int(parts[3])
    if cm == 0 and cd == 0:
        await state.update_data(edit_fid=fid, edit_field="cycle_days")
        await state.set_state(EditFriend.value)
        await cb.message.edit_text("🔄 Введи срок подписки в днях (число от 1 до 3650):", parse_mode="HTML")
        await cb.answer()
        return
    db.update_friend(fid, cycle_months=cm, cycle_days=cd)
    f = db.get_friend(fid)
    await cb.message.edit_text("✅ Цикл обновлён.\n\n" + friend_card_text(f), parse_mode="HTML",
                               reply_markup=friend_card_kb(fid, bool(f["telegram_chat_id"]), bool(f["paused"]), bool(f["pending_claim"])))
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
        elif field == "cycle_days":
            days = int(text)
            if days < 1 or days > 3650: raise ValueError("1–3650")
            db.update_friend(fid, cycle_months=0, cycle_days=days)
        elif field == "note":
            db.update_friend(fid, note="" if text == "-" else text)
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}\nПопробуй ещё раз:")
        return
    await state.clear()
    f = db.get_friend(fid)
    await message.answer("✅ <b>Сохранено!</b>\n\n" + friend_card_text(f), parse_mode="HTML",
                         reply_markup=friend_card_kb(fid, bool(f["telegram_chat_id"]), bool(f["paused"]), bool(f["pending_claim"])))

# --- АДМИН: оплата и заявки ---

@router.callback_query(F.data.startswith("pay_"))
async def paid_default(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    try:
        if f and f["pending_claim"]:
            db.resolve_claim(fid, approved=True, note="Подтверждено")
        updated = db.record_payment(fid)
        if f and f["telegram_chat_id"]:
            try:
                await cb.bot.send_message(
                    f["telegram_chat_id"],
                    f"✅ <b>Оплата принята!</b>\nСледующая дата: <code>{updated['next_payment_date']}</code>",
                    parse_mode="HTML", reply_markup=friend_menu_kb(fid, True))
            except Exception:
                pass
        f2 = db.get_friend(fid)
        await cb.message.edit_text(f"✅ Оплата записана.\n\n" + friend_card_text(f2), parse_mode="HTML",
                                   reply_markup=friend_card_kb(fid, bool(f2["telegram_chat_id"]), bool(f2["paused"]), False))
    except Exception as e:
        await cb.message.edit_text(f"Ошибка: {esc(e)}", reply_markup=back_menu_kb())
    await cb.answer("Записано ✅")

@router.callback_query(F.data.startswith("paycust_"))
async def paid_custom_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    await state.update_data(pay_fid=fid)
    await state.set_state(AdminPayAction.amount)
    await cb.message.answer("✏️ Введи сумму оплаты в рублях (можно с копейками):")
    await cb.answer()

@router.message(AdminPayAction.amount)
async def paid_custom_amount(message: Message, state: FSMContext):
    try:
        amount = float(message.text.replace(",", "."))
        if amount <= 0: raise ValueError
    except ValueError:
        await message.answer("❌ Введи положительное число:")
        return
    data = await state.get_data()
    fid = data["pay_fid"]
    await state.clear()
    f = db.get_friend(fid)
    if f and f["pending_claim"]:
        db.resolve_claim(fid, approved=True, note="Подтверждено с другой суммой", custom_amount=amount)
    else:
        db.record_payment(fid, amount=amount, method="Ручной ввод")
    f2 = db.get_friend(fid)
    if f2 and f2["telegram_chat_id"]:
        try:
            await message.bot.send_message(
                f2["telegram_chat_id"],
                f"✅ <b>Оплата принята!</b> ({fmt_money(amount)})\nСледующая дата: <code>{f2['next_payment_date']}</code>",
                parse_mode="HTML", reply_markup=friend_menu_kb(fid, True))
        except Exception:
            pass
    await message.answer(f"✅ Записано {fmt_money(amount)}.\n\n" + friend_card_text(f2), parse_mode="HTML",
                         reply_markup=friend_card_kb(fid, bool(f2["telegram_chat_id"]), bool(f2["paused"]), False))

@router.callback_query(F.data.startswith("claims_"))
async def claims_list(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    claims = db.get_pending_claims()
    if not claims:
        await cb.message.edit_text("📥 <b>Заявок об оплате нет.</b>", parse_mode="HTML", reply_markup=back_menu_kb())
        await cb.answer()
        return
    await cb.message.edit_text(
        f"📥 <b>Активные заявки ({len(claims)})</b>\nНажми на заявку, чтобы открыть карточку друга и подтвердить:",
        parse_mode="HTML", reply_markup=claims_list_kb(claims))
    await cb.answer()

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
    db.resolve_claim(fid, approved=True, note="Подтверждено админом")
    updated = db.get_friend(fid)
    if f["telegram_chat_id"]:
        try:
            await cb.bot.send_message(
                f["telegram_chat_id"],
                f"✅ <b>Оплата подтверждена!</b>\nСпасибо, {esc(f['name'])}!\nСледующая дата: <code>{updated['next_payment_date']}</code>",
                parse_mode="HTML", reply_markup=friend_menu_kb(fid, True))
        except Exception:
            pass
    await cb.message.edit_text("✅ Заявка подтверждена.\n\n" + friend_card_text(updated), parse_mode="HTML",
                               reply_markup=friend_card_kb(fid, bool(updated["telegram_chat_id"]), bool(updated["paused"]), False))
    await cb.answer("Подтверждено ✅")

@router.callback_query(F.data.startswith("claimamt_"))
async def claim_custom_amount_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    await state.update_data(pay_fid=fid, from_claim=True)
    await state.set_state(AdminPayAction.amount)
    await cb.message.answer("✏️ Введи сумму, которую подтверждаем:")
    await cb.answer()

@router.callback_query(F.data.startswith("claimno_"))
async def claim_reject_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    await state.update_data(reject_fid=fid)
    await state.set_state(ClaimAction.reject_reason)
    await cb.message.answer("❌ Напиши причину отклонения (её увидит друг), или отправь <code>-</code>:", parse_mode="HTML")
    await cb.answer()

@router.message(ClaimAction.reject_reason)
async def claim_reject_reason(message: Message, state: FSMContext):
    data = await state.get_data()
    fid = data["reject_fid"]
    reason = "" if message.text.strip() == "-" else message.text.strip()
    await state.clear()
    f = db.get_friend(fid)
    db.resolve_claim(fid, approved=False, note=reason)
    if f and f["telegram_chat_id"]:
        try:
            extra = f"\nПричина: <i>{esc(reason)}</i>" if reason else ""
            await message.bot.send_message(
                f["telegram_chat_id"],
                f"❌ <b>Заявка об оплате отклонена администратором.</b>{extra}\n\nПроверь перевод и попробуй снова.",
                parse_mode="HTML", reply_markup=friend_menu_kb(fid, True))
        except Exception:
            pass
    f2 = db.get_friend(fid)
    await message.answer(f"Заявка от <b>{esc(f2['name'])}</b> отклонена.", parse_mode="HTML",
                         reply_markup=friend_card_kb(fid, bool(f2["telegram_chat_id"]), bool(f2["paused"]), False))

# --- АДМИН: сообщение другу и ответ на поддержку ---

@router.callback_query(F.data.startswith("msgfriend_"))
async def msg_friend_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f or not f["telegram_chat_id"]:
        await cb.answer("У друга не подключён Telegram", show_alert=True)
        return
    await state.update_data(msg_fid=fid)
    await state.set_state(AdminReply.message)
    await cb.message.answer(f"💬 Введи сообщение для <b>{esc(f['name'])}</b>:", parse_mode="HTML")
    await cb.answer()

@router.callback_query(F.data.startswith("reply_"))
async def reply_to_support(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    chat_id = int(cb.data.split("_")[1])
    await state.update_data(reply_chat_id=chat_id)
    await state.set_state(AdminReply.message)
    await cb.message.answer("↩️ Введи ответ другу:")
    await cb.answer()

@router.message(AdminReply.message)
async def admin_reply_send(message: Message, state: FSMContext):
    data = await state.get_data()
    text = message.text.strip()
    await state.clear()
    if "msg_fid" in data:
        f = db.get_friend(data["msg_fid"])
        if f and f["telegram_chat_id"]:
            try:
                await message.bot.send_message(f["telegram_chat_id"], f"💬 <b>Сообщение от админа:</b>\n\n{esc(text)}", parse_mode="HTML")
                await message.answer("✅ Сообщение отправлено другу.", reply_markup=back_menu_kb())
            except Exception:
                await message.answer("❌ Не смог доставить (друг заблокировал бота?).")
    elif "reply_chat_id" in data:
        try:
            await message.bot.send_message(data["reply_chat_id"], f"💬 <b>Ответ администратора:</b>\n\n{esc(text)}", parse_mode="HTML")
            await message.answer("✅ Ответ отправлен.", reply_markup=back_menu_kb())
        except Exception:
            await message.answer("❌ Не смог отправить ответ.")

# --- АДМИН: отчёты, бэкап, восстановление ---

@router.callback_query(F.data == "reports_menu")
async def reports_menu(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await cb.message.edit_text(
        "🧾 <b>Отчёты и резервные копии</b>\n\n"
        "• <b>CSV</b> — таблица для Excel (друзья, платежи, заявки)\n"
        "• <b>JSON</b> — полный дамп для переноса\n"
        "• <b>.db</b> — файл SQLite базы\n"
        "• <b>Восстановление:</b> просто отправь боту файл <code>.db</code> документом",
        parse_mode="HTML", reply_markup=reports_menu_kb())
    await cb.answer()

@router.callback_query(F.data == "export_csv")
async def export_csv(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fs = db.list_friends()
    hist = db.get_history(limit=1000)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["=== ДРУЗЬЯ ==="])
    w.writerow(["ID", "Имя", "Тариф", "Сумма", "Цикл", "След. оплата", "Статус", "TG", "Username", "Заметка"])
    for f in fs:
        w.writerow([f["id"], f["name"], f["tariff"], f["monthly_amount"], cycle_label(f), f["next_payment_date"],
                    "Заморожен" if f["paused"] else "Активен",
                    "Да" if f["telegram_chat_id"] else "Нет", f.get("username", ""), f["note"]])
    w.writerow([])
    w.writerow(["=== ОПЛАТЫ ==="])
    w.writerow(["Дата", "Имя", "Сумма", "Способ", "Период с", "Период по", "Заметка"])
    for h in hist:
        w.writerow([h["paid_at"][:10], h["name"], h["amount"], h.get("method", ""),
                    h["period_start"], h["period_end"], h.get("note", "")])
    data = ("\ufeff" + buf.getvalue()).encode("utf-8")
    file = BufferedInputFile(data, filename=f"vpn_report_{date.today().isoformat()}.csv")
    await cb.message.answer_document(file, caption="📊 CSV-отчёт готов. Открой в Excel или Google Таблицах.")
    await cb.answer()

@router.callback_query(F.data == "export_json")
async def export_json(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    fs = db.list_friends()
    hist = db.get_history(limit=5000)
    dump = {"exported_at": datetime.now().isoformat(), "friends": fs, "payments": hist}
    raw = json.dumps(dump, ensure_ascii=False, indent=2).encode("utf-8")
    file = BufferedInputFile(raw, filename=f"vpn_backup_{date.today().isoformat()}.json")
    await cb.message.answer_document(file, caption="🧾 JSON-дамп базы готов.")
    await cb.answer()

@router.callback_query(F.data == "backup_now")
async def backup(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    if not os.path.exists("vpn_payments.db"):
        await cb.answer("База ещё не создана", show_alert=True)
        return
    file = FSInputFile("vpn_payments.db", filename=f"vpn_payments_{datetime.now():%Y-%m-%d_%H%M}.db")
    await cb.message.answer_document(file, caption="💾 Резервная копия базы данных.")
    await cb.answer()

@router.callback_query(F.data == "restore_info")
async def restore_info(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await cb.message.answer(
        "📥 <b>Как восстановить базу:</b>\n\n"
        "1. Скачай сохранённый файл <code>vpn_payments_....db</code> из истории чата\n"
        "2. Отправь его сюда в чат как <b>документ</b> (скрепка → Файл)\n"
        "3. Бот проверит файл и восстановит базу.",
        parse_mode="HTML")
    await cb.answer()

# --- АДМИН: настройки ---

@router.callback_query(F.data == "settings_menu")
async def settings_menu(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    paydet = db.get_setting("payment_details", "не заданы")
    rules = db.get_setting("rules_text", "не заданы")
    hour = db.get_setting("reminder_hour", "10")
    bhour = db.get_setting("backup_hour", "03")
    presets = get_presets()
    await cb.message.edit_text(
        "⚙️ <b>Настройки</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"💳 Реквизиты: <i>{esc(paydet)}</i>\n"
        f"📖 Правила: <i>{esc(rules[:80])}{'...' if len(rules) > 80 else ''}</i>\n"
        f"🏷 Шаблонов тарифов: <b>{len(presets)}</b>\n"
        f"⏰ Час напоминаний: <b>{hour}:00</b> (МСК)\n"
        f"💾 Час автобэкапа: <b>{bhour}:00</b> (МСК)",
        parse_mode="HTML", reply_markup=settings_menu_kb())
    await cb.answer()

@router.callback_query(F.data == "set_paydet")
async def set_paydet(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.set_state(SettingsStates.paydet)
    await cb.message.edit_text(
        "💳 <b>Реквизиты оплаты</b>\n\nВведи текст для друзей (например: <code>СБП +7 999 123-45-67 Сбер</code>).\nНапиши <code>-</code>, чтобы очистить.",
        parse_mode="HTML")
    await cb.answer()

@router.message(SettingsStates.paydet)
async def save_paydet(message: Message, state: FSMContext):
    val = "" if message.text.strip() == "-" else message.text.strip()
    db.set_setting("payment_details", val)
    await state.clear()
    await message.answer("✅ Реквизиты сохранены.", reply_markup=settings_menu_kb())

@router.callback_query(F.data == "set_rules")
async def set_rules(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.set_state(SettingsStates.rules)
    await cb.message.edit_text(
        "📖 <b>Правила / Инфо для друзей</b>\n\nВведи текст, который увидят друзья в разделе «Правила/Инфо».\nНапиши <code>-</code>, чтобы очистить.",
        parse_mode="HTML")
    await cb.answer()

@router.message(SettingsStates.rules)
async def save_rules(message: Message, state: FSMContext):
    val = "" if message.text.strip() == "-" else message.text.strip()
    db.set_setting("rules_text", val)
    await state.clear()
    await message.answer("✅ Правила сохранены.", reply_markup=settings_menu_kb())

@router.callback_query(F.data == "set_hour")
async def set_hour(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.set_state(SettingsStates.hour)
    await cb.message.edit_text("⏰ Введи час ежедневной рассылки напоминаний по Москве (0–23):")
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
    await message.answer(f"✅ Время напоминаний: <b>{h}:00</b> (МСК).", parse_mode="HTML", reply_markup=settings_menu_kb())

@router.callback_query(F.data == "set_bhour")
async def set_bhour(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.set_state(SettingsStates.bhour)
    await cb.message.edit_text("💾 Введи час ежедневного автобэкапа базы в твой чат (0–23):")
    await cb.answer()

@router.message(SettingsStates.bhour)
async def save_bhour(message: Message, state: FSMContext):
    try:
        h = int(message.text.strip())
        if not (0 <= h <= 23): raise ValueError
    except ValueError:
        await message.answer("❌ Введи число от 0 до 23:")
        return
    db.set_setting("backup_hour", str(h))
    await state.clear()
    await message.answer(f"✅ Автобэкап включён на <b>{h}:00</b> (МСК).", parse_mode="HTML", reply_markup=settings_menu_kb())

@router.callback_query(F.data == "set_presets")
async def presets_menu(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    presets = get_presets()
    lines = [f"• <b>{esc(p['name'])}</b> — {fmt_money(p['amount'])} ({p.get('months',1)} мес.)" for p in presets]
    await cb.message.edit_text(
        "🏷 <b>Шаблоны тарифов</b>\n" + "\n".join(lines),
        parse_mode="HTML", reply_markup=presets_manage_kb())
    await cb.answer()

@router.callback_query(F.data == "preset_reset")
async def preset_reset(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    db.set_setting("tariff_presets", "")
    await cb.answer("Сброшено на стандартные ✅", show_alert=True)
    await presets_menu(cb)

@router.callback_query(F.data == "preset_add")
async def preset_add(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.set_state(SettingsStates.preset_name)
    await cb.message.edit_text("🏷 Введи название нового тарифа (например <i>Семейный 5 устройств</i>):", parse_mode="HTML")
    await cb.answer()

@router.message(SettingsStates.preset_name)
async def preset_name(message: Message, state: FSMContext):
    await state.update_data(p_name=message.text.strip())
    await state.set_state(SettingsStates.preset_amount)
    await message.answer("💰 Введи сумму этого тарифа в рублях:")

@router.message(SettingsStates.preset_amount)
async def preset_amount(message: Message, state: FSMContext):
    try:
        amt = float(message.text.replace(",", "."))
    except ValueError:
        await message.answer("❌ Введи число:")
        return
    await state.update_data(p_amount=amt)
    await state.set_state(SettingsStates.preset_months)
    await message.answer("🔄 На сколько месяцев этот тариф? (число: 1, 3, 6, 12):")

@router.message(SettingsStates.preset_months)
async def preset_months(message: Message, state: FSMContext):
    try:
        m = int(message.text.strip())
        if m < 1 or m > 120: raise ValueError
    except ValueError:
        await message.answer("❌ Введи целое число месяцев (от 1 до 120):")
        return
    data = await state.get_data()
    await state.clear()
    presets = get_presets()
    presets.append({"name": data["p_name"], "amount": data["p_amount"], "months": m, "days": 0})
    db.set_setting("tariff_presets", json.dumps(presets, ensure_ascii=False))
    await message.answer("✅ Шаблон добавлен.", reply_markup=presets_manage_kb())

@router.callback_query(F.data == "set_bcast")
async def broadcast_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        await cb.answer("Только для админа", show_alert=True)
        return
    await state.set_state(SettingsStates.broadcast)
    await cb.message.edit_text("📢 <b>Рассылка</b>\n\nВведи сообщение — оно уйдёт всем друзьям с подключённым Telegram:", parse_mode="HTML")
    await cb.answer()

@router.message(SettingsStates.broadcast)
async def broadcast_send(message: Message, state: FSMContext):
    text = message.text.strip()
    await state.clear()
    fs = [f for f in db.list_friends() if f["telegram_chat_id"]]
    sent, failed = 0, 0
    for f in fs:
        try:
            await message.bot.send_message(f["telegram_chat_id"], f"📢 <b>Сообщение от админа:</b>\n\n{esc(text)}", parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
    await message.answer(f"📢 Рассылка завершена.\n✅ Доставлено: <b>{sent}</b>\n❌ Не доставлено: <b>{failed}</b>",
                         parse_mode="HTML", reply_markup=back_menu_kb())

# --- ДРУГ: личный кабинет, заявка с чеком, поддержка, настройки ---

@router.callback_query(F.data.startswith("fback_"))
async def friend_back(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f or f["telegram_chat_id"] != cb.from_user.id:
        await cb.answer("Не твоя кнопка", show_alert=True)
        return
    await cb.message.edit_text(friend_cabinet_text(f), parse_mode="HTML",
                               reply_markup=friend_menu_kb(fid, bool(f.get("notify_enabled", 1))))
    await cb.answer()

@router.callback_query(F.data.startswith("fpaid_"))
async def friend_paid_start(cb: CallbackQuery, state: FSMContext):
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f or f["telegram_chat_id"] != cb.from_user.id:
        await cb.answer("Это не твоя кнопка", show_alert=True)
        return
    if f["pending_claim"]:
        await cb.answer("Заявка уже отправлена, ждём подтверждения ⏳", show_alert=True)
        return
    await state.update_data(claim_fid=fid)
    await state.set_state(FriendClaim.waiting_proof)
    await cb.message.edit_text(
        "🧾 <b>Отправка подтверждения оплаты</b>\n\n"
        "Отправь фото/скриншот чека (или файл) сюда в чат.\n"
        "Если чека нет — нажми кнопку ниже 👇",
        parse_mode="HTML", reply_markup=friend_skip_kb(fid))
    await cb.answer()

@router.message(FriendClaim.waiting_proof, F.photo | F.document)
async def friend_claim_proof(message: Message, state: FSMContext):
    data = await state.get_data()
    fid = data.get("claim_fid")
    f = db.get_friend(fid) if fid else None
    if not f or f["telegram_chat_id"] != message.chat.id:
        await state.clear()
        return
    file_id = message.photo[-1].file_id if message.photo else message.document.file_id
    file_type = "photo" if message.photo else "document"
    comment = (message.caption or "").strip()
    await state.clear()
    try:
        db.create_claim(fid, file_id=file_id, file_type=file_type, comment=comment)
    except Exception as e:
        await message.answer(f"Ошибка: {esc(e)}")
        return
    owner = db.get_owner()
    if owner:
        try:
            cap = (
                f"💳 <b>Заявка об оплате (с чеком)!</b>\n"
                f"👤 {esc(f['name'])}\n"
                f"💰 Сумма: <b>{fmt_money(f['monthly_amount'])}</b>\n"
                f"📅 Дата: <code>{f['next_payment_date']}</code>"
            )
            if comment: cap += f"\n💬 Комментарий: <i>{esc(comment)}</i>"
            if file_type == "photo":
                await message.bot.send_photo(owner, file_id, caption=cap, parse_mode="HTML", reply_markup=claim_notify_kb(fid))
            else:
                await message.bot.send_document(owner, file_id, caption=cap, parse_mode="HTML", reply_markup=claim_notify_kb(fid))
        except Exception:
            pass
    f2 = db.get_friend(fid)
    await message.answer("✅ Заявка с чеком отправлена админу. Ждём подтверждения!",
                         parse_mode="HTML", reply_markup=friend_menu_kb(fid, True))

@router.callback_query(F.data.startswith("fskip_"))
async def friend_claim_skip(cb: CallbackQuery, state: FSMContext):
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f or f["telegram_chat_id"] != cb.from_user.id:
        await cb.answer("Не твоя кнопка", show_alert=True)
        return
    await state.clear()
    try:
        db.create_claim(fid, file_id=None, file_type="", comment="Без чека")
    except Exception as e:
        await cb.answer(str(e), show_alert=True)
        return
    owner = db.get_owner()
    if owner:
        try:
            await cb.bot.send_message(
                owner,
                f"💳 <b>{esc(f['name'])}</b> нажал(а) «Я оплатил(а)» (без чека)!\n"
                f"💰 Сумма: <b>{fmt_money(f['monthly_amount'])}</b>\n"
                f"📅 Дата: <code>{f['next_payment_date']}</code>",
                parse_mode="HTML", reply_markup=claim_notify_kb(fid))
        except Exception:
            pass
    await cb.message.edit_text(
        friend_cabinet_text(f) + "\n\n✅ Заявка отправлена админу. Ждём подтверждения!",
        parse_mode="HTML", reply_markup=friend_menu_kb(fid, True))
    await cb.answer("Отправлено ✅")

@router.callback_query(F.data.startswith("freq_"))
async def friend_req(cb: CallbackQuery):
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f or f["telegram_chat_id"] != cb.from_user.id:
        await cb.answer("Не твоя кнопка", show_alert=True)
        return
    paydet = db.get_setting("payment_details", "")
    text = f"💳 <b>Реквизиты для оплаты:</b>\n\n<code>{esc(paydet)}</code>" if paydet else "💳 Реквизиты пока не указаны. Напиши админу через «💬 Написать админу»."
    await cb.message.answer(text, parse_mode="HTML")
    await cb.answer()

@router.callback_query(F.data.startswith("frules_"))
async def friend_rules(cb: CallbackQuery):
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f or f["telegram_chat_id"] != cb.from_user.id:
        await cb.answer("Не твоя кнопка", show_alert=True)
        return
    rules = db.get_setting("rules_text", "")
    text = f"📖 <b>Правила и информация:</b>\n\n{esc(rules)}" if rules else "📖 Правила пока не заполнены администратором."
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

@router.callback_query(F.data.startswith("fsnoozemenu_"))
async def friend_snooze_menu(cb: CallbackQuery):
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f or f["telegram_chat_id"] != cb.from_user.id:
        await cb.answer("Не твоя кнопка", show_alert=True)
        return
    await cb.message.edit_text("⏰ На сколько отложить напоминание?", reply_markup=friend_snooze_kb(fid))
    await cb.answer()

@router.callback_query(F.data.startswith("fsnooze_"))
async def friend_snooze(cb: CallbackQuery, state: FSMContext):
    parts = cb.data.split("_")
    if len(parts) < 3:
        return
    fid, days = int(parts[1]), int(parts[2])
    f = db.get_friend(fid)
    if not f or f["telegram_chat_id"] != cb.from_user.id:
        await cb.answer("Не твоя кнопка", show_alert=True)
        return
    until = (date.today() + relativedelta(days=days)).isoformat()
    db.update_friend(fid, snooze_until=until, reminded_for_date=None)
    await cb.answer(f"Ок, напомню через {days} дн. ⏰", show_alert=True)

@router.callback_query(F.data.startswith("ftoggle_"))
async def friend_toggle_notify(cb: CallbackQuery):
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f or f["telegram_chat_id"] != cb.from_user.id:
        await cb.answer("Не твоя кнопка", show_alert=True)
        return
    new_val = 0 if f.get("notify_enabled", 1) else 1
    db.update_friend(fid, notify_enabled=new_val)
    f = db.get_friend(fid)
    await cb.message.edit_text(friend_cabinet_text(f), parse_mode="HTML",
                               reply_markup=friend_menu_kb(fid, bool(new_val)))
    await cb.answer("Напоминания включены 🔔" if new_val else "Напоминания выключены 🔕")

@router.callback_query(F.data.startswith("fsupport_"))
async def friend_support_start(cb: CallbackQuery, state: FSMContext):
    fid = int(cb.data.split("_")[1])
    f = db.get_friend(fid)
    if not f or f["telegram_chat_id"] != cb.from_user.id:
        await cb.answer("Не твоя кнопка", show_alert=True)
        return
    await state.update_data(support_fid=fid)
    await state.set_state(FriendSupport.message)
    await cb.message.answer("💬 Напиши сообщение администратору (я передам и пришлю ответ):")
    await cb.answer()

@router.message(FriendSupport.message)
async def friend_support_send(message: Message, state: FSMContext):
    data = await state.get_data()
    fid = data.get("support_fid")
    text = message.text.strip()
    await state.clear()
    f = db.get_friend(fid) if fid else None
    owner = db.get_owner()
    if f and owner:
        try:
            await message.bot.send_message(
                owner,
                f"💬 <b>Сообщение от друга {esc(f['name'])}:</b>\n\n{esc(text)}",
                parse_mode="HTML", reply_markup=reply_to_friend_kb(message.chat.id))
            await message.answer("✅ Сообщение отправлено админу.")
        except Exception:
            await message.answer("❌ Не смог доставить сообщение.")
    else:
        await message.answer("Не удалось отправить.")

# --- ВОССТАНОВЛЕНИЕ БАЗЫ ИЗ ФАЙЛА .db ---

@router.message(F.document)
async def handle_document(message: Message):
    if not is_admin(message.from_user.id):
        return
    doc = message.document
    if not doc.file_name or not doc.file_name.lower().endswith(".db"):
        return
    tmp_path = "restore_tmp.db"
    try:
        await message.bot.download(doc, destination=tmp_path)
        import sqlite3
        c = sqlite3.connect(tmp_path)
        tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        c.close()
        if "friends" not in tables:
            os.remove(tmp_path)
            await message.answer("❌ Этот файл не похож на базу бота (нет таблицы friends).")
            return
        os.replace(tmp_path, db.DB_PATH)
        db.init_db()
        await message.answer("✅ <b>База данных успешно восстановлена!</b>", parse_mode="HTML", reply_markup=back_menu_kb())
    except Exception as e:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        await message.answer(f"❌ Ошибка восстановления: {esc(e)}")
