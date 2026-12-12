import os
import asyncio
from dotenv import load_dotenv
from telegram import Bot

load_dotenv()

async def main():
    token = os.getenv("BOT_TOKEN")
    channel_id = int(os.getenv("VIP_CHANNEL_ID"))

    async with Bot(token) as bot:
        invite = await bot.create_chat_invite_link(
            chat_id=channel_id,
            member_limit=1,
            name="Pulse Pro Test"
        )

        print("\nPULSE PRO INVITATION CREATED!")
        print(invite.invite_link)

asyncio.run(main())
