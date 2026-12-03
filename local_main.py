
import asyncio
import logging

from aiogram import Bot
from main import bot, dp, install_bot_commands

logging.basicConfig(level=logging.INFO)


async def main():
    logging.info("Starting Isakov AI in local polling mode")

    await bot.delete_webhook(drop_pending_updates=False)
    await install_bot_commands()

    try:
        await dp.start_polling(
            bot,
            allowed_updates=dp.resolve_used_update_types(),
        )
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
