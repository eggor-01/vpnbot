import asyncio
import logging
from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand, ErrorEvent
from aiogram.fsm.storage.memory import MemoryStorage

import database as db
import handlers
from scheduler import setup_scheduler
from config import BOT_TOKEN

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

async def set_commands(bot: Bot):
    await bot.set_my_commands([
        BotCommand(command="start", description="Главное меню / Личный кабинет"),
        BotCommand(command="menu", description="Открыть меню"),
        BotCommand(command="status", description="Статус и сводка"),
        BotCommand(command="cancel", description="Отменить текущий ввод"),
        BotCommand(command="help", description="Помощь"),
    ])

async def main():
    db.init_db()
    bot = Bot(token=BOT_TOKEN)
    await set_commands(bot)
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(handlers.router)

    @dp.errors()
    async def on_error(event: ErrorEvent):
        logging.exception("Ошибка: %s", event.exception)
        update = event.update
        chat_id = None
        if update.message:
            chat_id = update.message.chat.id
        elif update.callback_query and update.callback_query.message:
            chat_id = update.callback_query.message.chat.id
        if chat_id:
            try:
                await bot.send_message(chat_id, "😔 Что-то пошло не так. Нажми /menu, чтобы вернуться в меню.")
            except Exception:
                pass
        return True

    scheduler = setup_scheduler(bot)
    scheduler.start()
    try:
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown()
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
