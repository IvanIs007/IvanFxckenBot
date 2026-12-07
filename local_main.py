import asyncio
import logging

import main as bot_main
import storage

logging.basicConfig(level=logging.INFO)

async def main():
    logging.info("Starting IvanFucken AI with PostgreSQL persistence")
    await storage.connect()
    try:
        await storage.load(bot_main)
        bot_main.dp.update.outer_middleware(storage.PersistenceMiddleware(bot_main))
        await bot_main.bot.delete_webhook(drop_pending_updates=False)
        await bot_main.install_bot_commands()
        await bot_main.dp.start_polling(
            bot_main.bot,
            allowed_updates=bot_main.dp.resolve_used_update_types(),
            handle_as_tasks=False,
        )
    finally:
        await storage.close()
        await bot_main.bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
