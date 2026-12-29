import asyncio
import logging
from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand
from aiogram.fsm.storage.memory import MemoryStorage

import database as db
import handlers
from scheduler import setup_scheduler
from config import BOT_TOKEN

logging.basicConfig(level=logging.INFO)

async def set_commands(bot: Bot):
    await bot.set_my_commands([
        BotCommand(command="start", description="Главное меню / Личный кабинет"),
        BotCommand(command="menu", description="Открыть меню"),
        BotCommand(command="status", description="Статус / Сводка"),
        BotCommand(command="help", description="Помощь"),
    ])

async def main():
    db.init_db()
    bot = Bot(token=BOT_TOKEN)
    await set_commands(bot)
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(handlers.router)
    scheduler = setup_scheduler(bot)
    scheduler.start()
    try:
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown()
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
