import json
import database as db

def btn(text, data):
    from aiogram.types import InlineKeyboardButton
    return InlineKeyboardButton(text=text, callback_data=data)

def kb(rows):
    from aiogram.types import InlineKeyboardMarkup
    return InlineKeyboardMarkup(inline_keyboard=rows)

def default_presets():
    return [
        {"name": "1 устройство", "amount": 150, "months": 1, "days": 0},
        {"name": "2 устройства", "amount": 250, "months": 1, "days": 0},
        {"name": "Семья (5 уст.)", "amount": 400, "months": 1, "days": 0},
        {"name": "На 3 месяца", "amount": 400, "months": 3, "days": 0},
        {"name": "На год", "amount": 1500, "months": 12, "days": 0},
    ]

def get_presets():
    raw = db.get_setting("tariff_presets")
    if not raw:
        return default_presets()
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) and data else default_presets()
    except Exception:
        return default_presets()

def cancel_row(action="cancel"):
    return [btn("❌ Отмена", action)]

def back_menu_kb():
    return kb([[btn("🏠 Главное меню", "main_menu")]])

def main_menu(pending_count=0, overdue_count=0):
    claim_label = f"📥 Заявки ({pending_count})" if pending_count else "📥 Заявки"
    overdue_label = f"🔴 Долги ({overdue_count})" if overdue_count else "👥 Друзья"
    return kb([
        [btn("📊 Панель", "dashboard"), btn(claim_label, "claims_0")],
        [btn(overdue_label, "fil_over_0"), btn("📅 График", "timeline")],
        [btn("➕ Добавить друга", "add_start"), btn("🔍 Поиск", "search_start")],
        [btn("🧾 Отчёты и бэкап", "reports_menu"), btn("⚙️ Настройки", "settings_menu")],
        [btn("📢 Рассылка", "set_bcast")],
    ])

def dashboard_kb(has_overdue=False, has_undo=False):
    rows = []
    if has_overdue:
        rows.append([btn("🔔 Напомнить всем должникам", "nudge_all_overdue")])
    if has_undo:
        rows.append([btn("⏪ Отменить последнюю оплату", "undo_payment")])
    rows.append([btn("📅 График оплат", "timeline"), btn("🏠 В меню", "main_menu")])
    return kb(rows)

def friends_filter_row(mode="all"):
    return [
        btn("• Все •" if mode == "all" else "Все", "fil_all_0"),
        btn("• 🟢 ОК •" if mode == "ok" else "🟢 ОК", "fil_ok_0"),
        btn("• 🟡 Скоро •" if mode == "soon" else "🟡 Скоро", "fil_soon_0"),
        btn("• 🔴 Долг •" if mode == "over" else "🔴 Долг", "fil_over_0"),
    ]

def friends_kb(friends, mode="all", page=0, total_pages=1):
    rows = [friends_filter_row(mode)]
    rows.append([
        btn("• 💳 Заявки •" if mode == "claims" else "💳 Заявки", "fil_claims_0"),
        btn("• 🧊 Пауза •" if mode == "paused" else "🧊 Пауза", "fil_paused_0"),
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
            nav.append(btn("⬅️ Назад", f"fil_{mode}_{page-1}"))
        nav.append(btn(f"{page+1} / {total_pages}", "noop"))
        if page < total_pages - 1:
            nav.append(btn("Вперёд ➡️", f"fil_{mode}_{page+1}"))
        rows.append(nav)
    rows.append([btn("➕ Добавить", "add_start"), btn("🔍 Поиск", "search_start"), btn("🏠 Меню", "main_menu")])
    return kb(rows)

def status_icon(f):
    if f.get("paused"): return "🧊"
    if f.get("pending_claim"): return "💳"
    from datetime import date
    d = date.fromisoformat(f["next_payment_date"])
    left = (d - db.today_msk()).days
    if left < 0: return "🔴"
    if left <= f.get("reminder_days", 3): return "🟡"
    return "🟢"

def friend_card_kb(f):
    fid = f["id"]
    rows = []
    if f.get("pending_claim"):
        ctype = f.get("pending_type") or "payment"
        rows.append([btn(f"✅ Подтвердить ({ctype})", f"claimok_{fid}"), btn("✏️ Своя сумма", f"claimamt_{fid}")])
        rows.append([btn("❌ Отклонить заявку", f"claimno_{fid}")])
    else:
        rows.append([btn("✅ Оплата (полная сумма)", f"pay_{fid}"), btn("✏️ Своя сумма", f"paycust_{fid}")])
    rows.append([btn("📅 Перенести дату", f"qdate_menu_{fid}"), btn("🔔 Напомнить сейчас", f"nudge_{fid}")])
    rows.append([btn("✏️ Изменить", f"edit_{fid}"), btn("📜 История и LTV", f"hist_{fid}")])
    rows.append([btn("▶️ Разморозить" if f["paused"] else "🧊 Заморозить", f"pause_{fid}")])
    rows.append([btn("🔗 Ссылка другу", f"invite_{fid}"), btn("💬 Написать другу", f"msgfriend_{fid}")])
    if f.get("telegram_chat_id"):
        rows.append([btn("❌ Отвязать Telegram", f"unlink_{fid}")])
    rows.append([btn("🗑 Удалить", f"del_{fid}"), btn("⬅️ К списку", "fil_all_0")])
    return kb(rows)

def quick_date_kb(fid):
    return kb([
        [btn("⏩ +7 дней", f"qdate_{fid}_d_7"), btn("⏩ +14 дней", f"qdate_{fid}_d_14")],
        [btn("⏩ +1 месяц", f"qdate_{fid}_m_1"), btn("⏩ +3 месяца", f"qdate_{fid}_m_3")],
        [btn("📅 Ввести дату вручную", f"qdate_custom_{fid}")],
        [btn("⬅️ Назад к карточке", f"card_{fid}")],
    ])

def delete_confirm_kb(fid):
    return kb([
        [btn("🗑 Да, удалить", f"delok_{fid}"), btn("Отмена", f"card_{fid}")],
    ])

def edit_friend_kb(fid):
    return kb([
        [btn("👤 Имя", f"ef_{fid}_name"), btn("🏷 Тариф", f"ef_{fid}_tariff")],
        [btn("💰 Сумма", f"ef_{fid}_amount"), btn("📅 Дата оплаты", f"ef_{fid}_date")],
        [btn("⏰ Дни напоминания", f"ef_{fid}_reminder"), btn("🔄 Цикл оплаты", f"ef_{fid}_cycle")],
        [btn("📝 Заметка", f"ef_{fid}_note")],
        [btn("⬅️ Назад к карточке", f"card_{fid}")],
    ])

def cycle_select_kb(fid):
    return kb([
        [btn("1 месяц", f"ecycle_{fid}_1_0"), btn("3 месяца", f"ecycle_{fid}_3_0"), btn("6 месяцев", f"ecycle_{fid}_6_0")],
        [btn("12 месяцев", f"ecycle_{fid}_12_0"), btn("Свой срок в днях", f"ecycle_{fid}_0_0")],
        [btn("⬅️ Назад", f"edit_{fid}")],
    ])

def presets_select_kb(action_prefix, fid=None):
    presets = get_presets()
    rows = []
    for i, p in enumerate(presets):
        label = f"{p.get('name','Тариф')} — {p.get('amount',0)}₽"
        rows.append([btn(label, f"{action_prefix}_{fid}_{i}" if fid else f"{action_prefix}_{i}")])
    if fid:
        rows.append([btn("✏️ Ввести название вручную", f"ef_{fid}_tariff_custom")])
        rows.append([btn("⬅️ Назад", f"edit_{fid}")])
    else:
        rows.append([btn("✏️ Ввести тариф вручную", "add_custom_tariff")])
    return kb(rows)

def claims_list_kb(claims):
    rows = []
    icons = {"payment": "💳", "pause": "🏖", "tariff": "🔄"}
    for c in claims:
        ic = icons.get(c.get("claim_type", "payment"), "📄")
        if c.get("file_id"): ic += "🖼"
        rows.append([btn(f"{ic} {c['name']} — {c['amount']}₽", f"card_{c['friend_id']}")])
    rows.append([btn("🏠 В меню", "main_menu")])
    return kb(rows)

def claim_notify_kb(fid, ctype="payment"):
    rows = []
    if ctype == "payment":
        rows.append([btn("✅ Подтвердить", f"claimok_{fid}"), btn("✏️ Своя сумма", f"claimamt_{fid}")])
        rows.append([btn("❌ Отклонить", f"claimno_{fid}"), btn("👤 Карточка", f"card_{fid}")])
    else:
        rows.append([btn("✅ Одобрить", f"claimok_{fid}"), btn("❌ Отклонить", f"claimno_{fid}")])
        rows.append([btn("👤 Карточка друга", f"card_{fid}")])
    return kb(rows)

def timeline_kb():
    return kb([[btn("🏠 В меню", "main_menu")]])

def reports_menu_kb():
    return kb([
        [btn("📊 CSV отчёт", "export_csv"), btn("🧾 JSON дамп", "export_json")],
        [btn("💾 Скачать базу (.db)", "backup_now"), btn("📥 Восстановить базу", "restore_info")],
        [btn("🏠 В меню", "main_menu")],
    ])

def settings_menu_kb():
    return kb([
        [btn("💳 Реквизиты оплаты", "set_paydet"), btn("📖 Правила/Инфо", "set_rules")],
        [btn("🏷 Шаблоны тарифов", "set_presets"), btn("⏰ Час напоминаний", "set_hour")],
        [btn("💾 Час автобэкапа", "set_bhour"), btn("📢 Рассылка друзьям", "set_bcast")],
        [btn("🏠 В меню", "main_menu")],
    ])

def presets_manage_kb():
    return kb([
        [btn("➕ Добавить шаблон", "preset_add")],
        [btn("🔄 Сбросить на стандартные", "preset_reset")],
        [btn("⬅️ Назад", "settings_menu")],
    ])

def friend_menu_kb(f):
    fid = f["id"]
    bell = "🔕 Выключить напоминания" if f.get("notify_enabled", 1) else "🔔 Включить напоминания"
    rows = []
    if f.get("pending_claim"):
        ptype = {"payment": "оплата", "pause": "пауза", "tariff": "смена тарифа"}.get(f.get("pending_type"), "заявка")
        rows.append([btn(f"⏳ Заявка ({ptype}) на проверке", "noop")])
        rows.append([btn("❌ Отменить мою заявку", f"fcancelreq_{fid}")])
    else:
        rows.append([btn("💳 Я оплатил(а)", f"fpaid_{fid}"), btn("📋 Реквизиты", f"freq_{fid}")])
        rows.append([btn("🏖 Запросить паузу", f"fpause_menu_{fid}"), btn("🔄 Сменить тариф", f"ftariff_menu_{fid}")])
    rows.append([btn("📜 Мои оплаты", f"fhist_{fid}"), btn("⏰ Отложить", f"fsnoozemenu_{fid}")])
    rows.append([btn(bell, f"ftoggle_{fid}")])
    rows.append([btn("💬 Написать админу", f"fsupport_{fid}"), btn("📖 Правила/Инфо", f"frules_{fid}")])
    return kb(rows)

def friend_pay_options_kb(fid):
    return kb([
        [btn("📸 Прикрепить чек", f"fproof_{fid}")],
        [btn("✅ Оплатил(а) без чека", f"fnoproof_{fid}")],
        [btn("✏️ Частичная оплата / комментарий", f"fpartial_{fid}")],
        [btn("⬅️ Назад", f"fback_{fid}")],
    ])

def friend_snooze_kb(fid):
    return kb([
        [btn("⏰ Напомнить завтра", f"fsnooze_{fid}_1"), btn("⏰ Через 3 дня", f"fsnooze_{fid}_3")],
        [btn("⏰ Через 7 дней", f"fsnooze_{fid}_7")],
        [btn("⬅️ Назад", f"fback_{fid}")],
    ])

def friend_pause_kb(fid):
    return kb([
        [btn("🏖 На 7 дней", f"fpause_{fid}_7"), btn("🏖 На 14 дней", f"fpause_{fid}_14"), btn("🏖 На 30 дней", f"fpause_{fid}_30")],
        [btn("✏️ Указать причину/срок текстом", f"fpause_custom_{fid}")],
        [btn("⬅️ Назад", f"fback_{fid}")],
    ])

def friend_tariff_kb(fid):
    presets = get_presets()
    rows = []
    for i, p in enumerate(presets):
        rows.append([btn(f"{p.get('name')} — {p.get('amount')}₽", f"ftariff_{fid}_{i}")])
    rows.append([btn("✏️ Другой тариф (написать)", f"ftariff_custom_{fid}")])
    rows.append([btn("⬅️ Назад", f"fback_{fid}")])
    return kb(rows)

def friend_reminder_kb(fid):
    return kb([
        [btn("💳 Я оплатил(а)", f"fpaid_{fid}"), btn("📋 Реквизиты", f"freq_{fid}")],
        [btn("⏰ Напомнить завтра", f"fsnooze_{fid}_1"), btn("⏰ Через 3 дня", f"fsnooze_{fid}_3")],
        [btn("💬 Написать админу", f"fsupport_{fid}")],
    ])

def reply_to_friend_kb(chat_id, fid):
    return kb([
        [btn("↩️ Ответить", f"reply_{chat_id}"), btn("👤 Карточка друга", f"card_{fid}")],
    ])

def confirm_cancel_kb(back_cb="main_menu"):
    return kb([
        [btn("✅ Да", "confirm_yes"), btn("❌ Отмена", back_cb)],
    ])
