from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

def main_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Друзья", callback_data="friends_list")],
        [InlineKeyboardButton(text="➕ Добавить друга", callback_data="friend_add")],
        [InlineKeyboardButton(text="📊 Статистика", callback_data="stats")],
        [InlineKeyboardButton(text="📜 История", callback_data="history")],
        [InlineKeyboardButton(text="💾 Сохранить базу в чат", callback_data="backup_now")],
    ])

def friends_kb(friends):
    rows = []
    for f in friends:
        label = f"{f['name']} [{f['tariff']}] — {f['monthly_amount']}₽" if f.get("tariff") else f"{f['name']} — {f['monthly_amount']}₽"
        if f.get("telegram_chat_id"):
            label += " ✅"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"card_{f['id']}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="main_menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def friend_card_kb(fid, is_linked=False):
    rows = [
        [InlineKeyboardButton(text="💰 Отметить оплату", callback_data=f"pay_{fid}")],
        [InlineKeyboardButton(text="✏️ Изменить", callback_data=f"edit_{fid}")],
        [InlineKeyboardButton(text="📜 История", callback_data=f"hist_{fid}")],
    ]
    if is_linked:
        rows.append([InlineKeyboardButton(text="🔗 Новая ссылка для друга", callback_data=f"invite_{fid}")])
        rows.append([InlineKeyboardButton(text="❌ Отвязать Telegram друга", callback_data=f"unlink_{fid}")])
    else:
        rows.append([InlineKeyboardButton(text="🔗 Ссылка для друга (подключить)", callback_data=f"invite_{fid}")])
    rows.append([InlineKeyboardButton(text="🗑 Удалить", callback_data=f"del_{fid}")])
    rows.append([InlineKeyboardButton(text="⬅️ К списку", callback_data="friends_list")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def edit_friend_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Имя", callback_data=f"ef_{fid}_name")],
        [InlineKeyboardButton(text="Тариф", callback_data=f"ef_{fid}_tariff")],
        [InlineKeyboardButton(text="Сумма", callback_data=f"ef_{fid}_amount")],
        [InlineKeyboardButton(text="Дата оплаты", callback_data=f"ef_{fid}_date")],
        [InlineKeyboardButton(text="Дни напоминания", callback_data=f"ef_{fid}_reminder")],
        [InlineKeyboardButton(text="Заметка", callback_data=f"ef_{fid}_note")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"card_{fid}")],
    ])

def friend_menu_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Я оплатил", callback_data=f"friend_paid_{fid}")],
    ])

def confirm_pay_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить оплату", callback_data=f"pay_{fid}")],
    ])
