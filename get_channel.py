
import os
import asyncio
from dotenv import load_dotenv
from telegram import Bot

load_dotenv()

async def main():
    async with Bot(os.getenv("BOT_TOKEN")) as bot:
        print("Pulse Bot connected!")

        updates = await bot.get_updates(timeout=30)

        for update in updates:
            if update.channel_post:
                chat = update.channel_post.chat
                print("\nPULSE PRO FOUND!")
                print("Channel name:", chat.title)
                print("Channel ID:", chat.id)

        print("\nFinished checking updates.")

asyncio.run(main())
