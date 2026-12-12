
import os
import asyncio
from dotenv import load_dotenv
from telegram import Bot

load_dotenv()

async def main():
    token = os.getenv("BOT_TOKEN")

    async with Bot(token) as bot:
        me = await bot.get_me()
        print("Connected to:", me.username)

        print("\nEnter the Pulse Pro channel ID when available.")

        channel_id = input("Channel ID: ").strip()

        try:
            chat = await bot.get_chat(int(channel_id))
            member = await bot.get_chat_member(
                chat.id, me.id
            )

            print("Channel:", chat.title)
            print("Channel ID:", chat.id)
            print("Bot status:", member.status)

        except Exception as error:
            print("Telegram error:", error)

asyncio.run(main())
