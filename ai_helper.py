import os
import logging
from google import genai
from google.genai import types
from telegram import Update
from telegram.ext import CommandHandler, MessageHandler, filters, ContextTypes

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
ADMIN_ID = int(os.getenv("ADMIN_ID") or "6813432941")

client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

SYSTEM_PROMPT = """
You are Nemcy, the official AI assistant for Pulse Pro, a private Telegram community offering curated market insights, educational resources, and premium updates.
Membership plans (30 days):
- Pulse Pro Basic: KSh 100
- Pulse Pro Standard: KSh 200
- Pulse Pro Premium: KSh 300
Users can subscribe anytime using /plans and check their status with /status.
Keep answers concise, helpful, friendly, and tailored for Telegram. Never promise guaranteed financial profits.
""".strip()

async def generate_ai_reply(prompt: str, is_vip: bool = False) -> str:
    if not client:
        return "AI assistant is not configured yet. Please add GEMINI_API_KEY to .env."
    tier_note = (
        "The user is an ACTIVE VIP member—give thorough, priority help."
        if is_vip
        else "The user is not yet a VIP—help them clearly and invite them to check /plans when relevant."
    )
    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=f"{SYSTEM_PROMPT}\n{tier_note}",
                max_output_tokens=500,
                temperature=0.7,
            ),
        )
        return response.text or "I couldn't generate a response right now. Try /plans to explore memberships."
    except Exception as e:
        logging.error("Gemini AI error: %s", e)
        return "Sorry, I'm having trouble thinking right now. Use /plans to view memberships or try again shortly."

def register_ai_handlers(app, supabase):
    async def draft_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id != ADMIN_ID:
            return
        topic = " ".join(context.args) if context.args else "why joining Pulse Pro today is valuable"
        await update.message.reply_text("Drafting post with Gemini AI...")
        post = await generate_ai_reply(
            f"Write an engaging, clean Telegram channel post about: {topic}. Include a call-to-action to message @Nemcybot.",
            is_vip=True,
        )
        await update.message.reply_text(post)

    async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        res = supabase.table("subscribers").select("status").eq("telegram_user_id", user.id).execute().data
        is_vip = bool(res and res[0]["status"] == "active") or (user.id == ADMIN_ID)
        if not is_vip:
            await update.message.reply_text("AI Image & Chart Analysis is a *Pulse Pro VIP* feature. Use /plans to unlock instant chart breakdowns!", parse_mode="Markdown")
            return
        if not client:
            await update.message.reply_text("AI image analysis is not configured yet.")
            return
        await update.message.reply_text("Analyzing your image with Pulse Pro AI...")
        try:
            photo_file = await update.message.photo[-1].get_file()
            img_bytes = await photo_file.download_as_bytearray()
            caption = update.message.caption or "Analyze this chart or image clearly, highlighting key observations, levels, and takeaways for educational purposes."
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=[
                    types.Part.from_bytes(data=bytes(img_bytes), mime_type="image/jpeg"),
                    caption,
                ],
                config=types.GenerateContentConfig(
                    system_instruction=f"{SYSTEM_PROMPT}\nProvide an objective, educational breakdown. Remind the user this is educational analysis, not financial advice.",
                    max_output_tokens=600,
                    temperature=0.5,
                ),
            )
            await update.message.reply_text(response.text or "Could not analyze this image.")
        except Exception as e:
            logging.error("Gemini Vision error: %s", e)
            await update.message.reply_text("Sorry, I couldn't analyze that image right now. Please try again.")

    app.add_handler(CommandHandler("draft", draft_cmd))
    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
