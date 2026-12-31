import asyncio
import logging

import twitchio

from alfrd_bot.bot import Bot
from alfrd_bot.config import load_config
from alfrd_bot.storage import Storage


async def run() -> None:
    config = load_config()
    storage = await Storage.open("alfrd-bot.db")
    try:
        async with Bot(config, storage) as bot:
            await bot.start(load_tokens=False, save_tokens=False)
    finally:
        await storage.close()


def main() -> None:
    twitchio.utils.setup_logging(level=logging.INFO)
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
