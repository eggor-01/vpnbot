import json
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

def default_presets():
    return [
        {"name": "1 устройство", "amount": 150, "months": 1, "days": 0},
        {"name": "2 устройства", "amount": 250, "months": 1, "days": 0},
        {"name": "Семья (5 уст.)", "amount": 400, "months": 1, "days": 0},
        {"name": "На 3 месяца", "amount": 400, "months": 3, "days": 0},
        {"name": "На год", "amount": 1500, "months": 12, "days": 0},
    ]

def get_presets():
    import database as db
    raw = db.get_setting("tariff_presets")
    if not raw:
        return default_presets()
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) and data else default_presets()
    except Exception:
        return default_presets()

def btn(text, data):
    return InlineKeyboardButton(text=text, callback_data=data)

def main_menu(pending_count=0, overdue_count=0):
    claim_label = f"📥 Заявки ({pending_count})" if pending_count else "📥 Заявки"
    overdue_label = f"🔴 Долги ({overdue_count})" if overdue_count else "👥 Друзья"
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("📊 Панель", "dashboard"), btn(claim_label, "claims_0")],
        [btn("👥 Друзья", "fil_all_0"), btn("➕ Добавить друга", "add_start")],
        [btn("🔍 Поиск", "search_start"), btn("🧾 Отчёты и бэкап", "reports_menu")],
        [btn("⚙️ Настройки", "settings_menu"), btn("📢 Рассылка", "set_bcast")],
    ])

def back_menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[btn("🏠 Главное меню", "main_menu")]])

def friends_filter_row(mode="all"):
    return [
        btn("• Все •" if mode == "all" else "Все", "fil_all_0"),
        btn("🟢 ОК" if mode != "ok" else "• 🟢 ОК •", "fil_ok_0"),
        btn("🟡 Скоро", "fil_soon_0"),
        btn("🔴 Долг", "fil_over_0"),
    ]

def friends_kb(friends, mode="all", page=0, total_pages=1):
    rows = [friends_filter_row(mode)]
    rows.append([
        btn("💳 Заявки" if mode != "claims" else "• 💳 Заявки •", "fil_claims_0"),
        btn("🧊 Заморожены", "fil_paused_0"),
    ])
    for f in friends:
        icon = status_icon(f)
        amount = int(f["monthly_amount"]) if float(f["monthly_amount"]).is_integer() else f["monthly_amount"]
        label = f"{icon} {f['name']} — {amount}₽"
        if f.get("pending_claim"): label += " 💳"
        rows.append([btn(label, f"card_{f['id']}")])
    if total_pages > 1:
        nav = []
        if page > 0:
            nav.append(btn("⬅️", f"fil_{mode}_{page-1}"))
        nav.append(btn(f"{page+1}/{total_pages}", "noop"))
        if page < total_pages - 1:
            nav.append(btn("➡️", f"fil_{mode}_{page+1}"))
        rows.append(nav)
    rows.append([btn("➕ Добавить", "add_start"), btn("🔍 Поиск", "search_start"), btn("🏠 Меню", "main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def status_icon(f):
    if f.get("paused"): return "🧊"
    if f.get("pending_claim"): return "💳"
    from datetime import date
    d = date.fromisoformat(f["next_payment_date"])
    left = (d - date.today()).days
    if left < 0: return "🔴"
    if left <= f.get("reminder_days", 3): return "🟡"
    return "🟢"

def friend_card_kb(fid, is_linked=False, paused=False, pending=False):
    rows = []
    if pending:
        rows.append([btn("✅ Подтвердить", f"claimok_{fid}"), btn("✏️ Своя сумма", f"claimamt_{fid}"), btn("❌ Отклонить", f"claimno_{fid}")])
    else:
        rows.append([btn("✅ Отметить оплату", f"pay_{fid}"), btn("✏️ Своя сумма", f"paycust_{fid}")])
    rows.append([
        btn("🔔 Напомнить сейчас", f"nudge_{fid}"),
        btn("▶️ Разморозить" if paused else "🧊 Заморозить", f"pause_{fid}"),
    ])
    rows.append([
        btn("✏️ Изменить", f"edit_{fid}"),
        btn("📜 История", f"hist_{fid}"),
    ])
    rows.append([
        btn("🔗 Новая ссылка" if is_linked else "🔗 Ссылка другу", f"invite_{fid}"),
        btn("💬 Написать другу", f"msgfriend_{fid}"),
    ])
    if is_linked:
        rows.append([btn("❌ Отвязать Telegram", f"unlink_{fid}")])
    rows.append([
        btn("🗑 Удалить", f"del_{fid}"),
        btn("⬅️ К списку", "fil_all_0"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def delete_confirm_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("🗑 Да, удалить", f"delok_{fid}"), btn("Отмена", f"card_{fid}")],
    ])

def edit_friend_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("👤 Имя", f"ef_{fid}_name"), btn("🏷 Тариф", f"ef_{fid}_tariff")],
        [btn("💰 Сумма", f"ef_{fid}_amount"), btn("📅 Дата оплаты", f"ef_{fid}_date")],
        [btn("⏰ Дни напоминания", f"ef_{fid}_reminder"), btn("🔄 Цикл оплаты", f"ef_{fid}_cycle")],
        [btn("📝 Заметка", f"ef_{fid}_note")],
        [btn("⬅️ Назад к карточке", f"card_{fid}")],
    ])

def cycle_select_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("1 месяц", f"ecycle_{fid}_1_0"), btn("3 месяца", f"ecycle_{fid}_3_0"),
         btn("6 месяцев", f"ecycle_{fid}_6_0")],
        [btn("12 месяцев", f"ecycle_{fid}_12_0"), btn("Свой срок (дни)", f"ecycle_{fid}_0_0")],
        [btn("⬅️ Назад", f"edit_{fid}")],
    ])

def presets_select_kb(action_prefix, fid=None):
    presets = get_presets()
    rows = []
    for i, p in enumerate(presets):
        label = f"{p.get('name','Тариф')} — {p.get('amount',0)}₽"
        rows.append([btn(label, f"{action_prefix}_{fid}_{i}" if fid else f"{action_prefix}_{i}")])
    if fid:
        rows.append([btn("✏️ Ввести вручную", f"ef_{fid}_tariff_custom")])
        rows.append([btn("⬅️ Назад", f"edit_{fid}")])
    else:
        rows.append([btn("✏️ Ввести вручную", "add_custom_tariff")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def claims_list_kb(claims):
    rows = []
    for c in claims:
        icon = "🖼" if c.get("file_id") else "📄"
        rows.append([btn(f"{icon} {c['name']} — {c['amount']}₽", f"card_{c['friend_id']}")])
    rows.append([btn("🏠 В меню", "main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def claim_notify_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("✅ Подтвердить", f"claimok_{fid}"), btn("✏️ Своя сумма", f"claimamt_{fid}")],
        [btn("❌ Отклонить", f"claimno_{fid}"), btn("👤 Карточка", f"card_{fid}")],
    ])

def reports_menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("📊 CSV отчёт", "export_csv"), btn("🧾 JSON дамп", "export_json")],
        [btn("💾 Скачать базу (.db)", "backup_now"), btn("📥 Восстановить базу", "restore_info")],
        [btn("🏠 В меню", "main_menu")],
    ])

def settings_menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("💳 Реквизиты оплаты", "set_paydet"), btn("📖 Правила/Инфо", "set_rules")],
        [btn("🏷 Шаблоны тарифов", "set_presets"), btn("⏰ Час напоминаний", "set_hour")],
        [btn("💾 Час автобэкапа", "set_bhour"), btn("📢 Рассылка друзьям", "set_bcast")],
        [btn("🏠 В меню", "main_menu")],
    ])

def presets_manage_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("➕ Добавить шаблон", "preset_add")],
        [btn("🔄 Сбросить на стандартные", "preset_reset")],
        [btn("⬅️ Назад", "settings_menu")],
    ])

def friend_menu_kb(fid, notify_enabled=True):
    bell = "🔕 Выключить напоминания" if notify_enabled else "🔔 Включить напоминания"
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("💳 Я оплатил(а)", f"fpaid_{fid}"), btn("📋 Реквизиты", f"freq_{fid}")],
        [btn("📜 Мои оплаты", f"fhist_{fid}"), btn("⏰ Отложить", f"fsnoozemenu_{fid}")],
        [btn(bell, f"ftoggle_{fid}")],
        [btn("💬 Написать админу", f"fsupport_{fid}"), btn("📖 Правила/Инфо", f"frules_{fid}")],
    ])

def friend_snooze_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("⏰ Напомнить завтра", f"fsnooze_{fid}_1"),
         btn("⏰ Через 3 дня", f"fsnooze_{fid}_3")],
        [btn("⬅️ Назад", f"fback_{fid}")],
    ])

def friend_skip_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("⏭ Отправить без чека", f"fskip_{fid}")],
        [btn("⬅️ Отмена", f"fback_{fid}")],
    ])

def friend_reminder_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("💳 Я оплатил(а)", f"fpaid_{fid}"), btn("📋 Реквизиты", f"freq_{fid}")],
        [btn("⏰ Напомнить завтра", f"fsnooze_{fid}_1"), btn("⏰ Через 3 дня", f"fsnooze_{fid}_3")],
    ])

def reply_to_friend_kb(chat_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("↩️ Ответить", f"reply_{chat_id}")],
    ])
