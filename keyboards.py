from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

def main_menu(pending_count=0):
    claim_label = f"📥 Заявки ({pending_count})" if pending_count else "📥 Заявки"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Панель", callback_data="dashboard"),
         InlineKeyboardButton(text=claim_label, callback_data="claims_list")],
        [InlineKeyboardButton(text="👥 Друзья", callback_data="friends_list"),
         InlineKeyboardButton(text="➕ Добавить друга", callback_data="friend_add")],
        [InlineKeyboardButton(text="🧾 Отчёты и бэкап", callback_data="reports_menu"),
         InlineKeyboardButton(text="⚙️ Настройки", callback_data="settings_menu")],
    ])

def back_menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🏠 В меню", callback_data="main_menu")]])

def friends_filter_kb(mode="all"):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=("• Все •" if mode == "all" else "Все"), callback_data="fil_all"),
         InlineKeyboardButton(text=("• Скоро •" if mode == "soon" else "🟡 Скоро"), callback_data="fil_soon"),
         InlineKeyboardButton(text=("• Должники •" if mode == "over" else "🔴 Должники"), callback_data="fil_over")],
        [InlineKeyboardButton(text="➕ Добавить", callback_data="friend_add"),
         InlineKeyboardButton(text="🏠 В меню", callback_data="main_menu")],
    ])

def friends_list_kb(friends, mode="all"):
    rows = []
    for f in friends:
        icon = status_icon(f)
        label = f"{icon} {f['name']}"
        if f.get("tariff"): label += f" [{f['tariff']}]"
        label += f" — {int(f['monthly_amount']) if f['monthly_amount'].is_integer() else f['monthly_amount']}₽"
        if f.get("pending_claim"): label += " 💳"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"card_{f['id']}")])
    rows.append([
        InlineKeyboardButton(text="🟢 Все", callback_data="fil_all"),
        InlineKeyboardButton(text="🟡 Скоро", callback_data="fil_soon"),
        InlineKeyboardButton(text="🔴 Долг", callback_data="fil_over"),
    ])
    rows.append([InlineKeyboardButton(text="🏠 В меню", callback_data="main_menu")])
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
        rows.append([InlineKeyboardButton(text="✅ Подтвердить оплату", callback_data=f"claimok_{fid}"),
                     InlineKeyboardButton(text="❌ Отклонить", callback_data=f"claimno_{fid}")])
    else:
        rows.append([InlineKeyboardButton(text="✅ Отметить оплату", callback_data=f"pay_{fid}")])
    rows.append([
        InlineKeyboardButton(text=("▶️ Разморозить" if paused else "🧊 Заморозить"), callback_data=f"togglepause_{fid}"),
        InlineKeyboardButton(text="✏️ Изменить", callback_data=f"edit_{fid}"),
    ])
    rows.append([
        InlineKeyboardButton(text="📜 История", callback_data=f"hist_{fid}"),
        InlineKeyboardButton(text="🔗 Ссылка другу" if not is_linked else "🔗 Новая ссылка", callback_data=f"invite_{fid}"),
    ])
    if is_linked:
        rows.append([InlineKeyboardButton(text="❌ Отвязать Telegram друга", callback_data=f"unlink_{fid}")])
    rows.append([
        InlineKeyboardButton(text="🗑 Удалить", callback_data=f"del_{fid}"),
        InlineKeyboardButton(text="⬅️ К списку", callback_data="friends_list"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def edit_friend_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👤 Имя", callback_data=f"ef_{fid}_name"),
         InlineKeyboardButton(text="🏷 Тариф", callback_data=f"ef_{fid}_tariff")],
        [InlineKeyboardButton(text="💰 Сумма", callback_data=f"ef_{fid}_amount"),
         InlineKeyboardButton(text="📅 Дата оплаты", callback_data=f"ef_{fid}_date")],
        [InlineKeyboardButton(text="⏰ Дни напоминания", callback_data=f"ef_{fid}_reminder"),
         InlineKeyboardButton(text="📝 Заметка", callback_data=f"ef_{fid}_note")],
        [InlineKeyboardButton(text="⬅️ Назад к карточке", callback_data=f"card_{fid}")],
    ])

def claims_list_kb(friends):
    rows = []
    for f in friends:
        rows.append([InlineKeyboardButton(
            text=f"💳 {f['name']} — {f['monthly_amount']} ₽",
            callback_data=f"card_{f['id']}"
        )])
    rows.append([InlineKeyboardButton(text="🏠 В меню", callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def confirm_pay_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"claimok_{fid}"),
         InlineKeyboardButton(text="❌ Отклонить", callback_data=f"claimno_{fid}")],
    ])

def reports_menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Скачать CSV отчёт", callback_data="export_csv")],
        [InlineKeyboardButton(text="💾 Скачать базу (.db)", callback_data="backup_now")],
        [InlineKeyboardButton(text="🏠 В меню", callback_data="main_menu")],
    ])

def settings_menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Реквизиты оплаты", callback_data="set_paydet")],
        [InlineKeyboardButton(text="⏰ Час рассылки", callback_data="set_hour")],
        [InlineKeyboardButton(text="📢 Рассылка друзьям", callback_data="broadcast")],
        [InlineKeyboardButton(text="🏠 В меню", callback_data="main_menu")],
    ])

def friend_menu_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Я оплатил(а)", callback_data=f"fpaid_{fid}")],
        [InlineKeyboardButton(text="📋 Реквизиты", callback_data=f"freq_{fid}"),
         InlineKeyboardButton(text="📜 Мои оплаты", callback_data=f"fhist_{fid}")],
        [InlineKeyboardButton(text="⏰ Напомнить завтра", callback_data=f"fsnooze_{fid}")],
    ])

def friend_reminder_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Я оплатил(а)", callback_data=f"fpaid_{fid}")],
        [InlineKeyboardButton(text="⏰ Напомнить завтра", callback_data=f"fsnooze_{fid}")],
    ])
