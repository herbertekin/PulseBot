import os
import logging
from datetime import datetime, timedelta, timezone
from telegram import Update
from telegram.ext import ContextTypes

ADMIN_ID = int(os.getenv("ADMIN_ID") or "6813432941")
VIP_CHANNEL_ID = int(os.getenv("VIP_CHANNEL_ID"))

def register_admin_and_jobs(app, supabase):
    async def check_expired(context: ContextTypes.DEFAULT_TYPE):
        now_iso = datetime.now(timezone.utc).isoformat()
        res = supabase.table("subscribers").select("*").eq("status", "active").lt("expires_at", now_iso).execute()
        for sub in (res.data or []):
            uid = sub["telegram_user_id"]
            try:
                await context.bot.ban_chat_member(chat_id=VIP_CHANNEL_ID, user_id=uid)
                await context.bot.unban_chat_member(chat_id=VIP_CHANNEL_ID, user_id=uid, only_if_banned=True)
                supabase.table("subscribers").update({"status": "expired", "updated_at": now_iso}).eq("telegram_user_id", uid).execute()
                await context.bot.send_message(chat_id=uid, text="Your Pulse Pro subscription expired. Use /plans to renew!")
                logging.info("Removed expired subscriber %s", uid)
            except Exception as e:
                logging.error("Failed to remove %s: %s", uid, e)

    async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id != ADMIN_ID:
            return
        active = supabase.table("subscribers").select("id", count="exact").eq("status", "active").execute()
        payments = supabase.table("payments").select("amount").eq("status", "completed").execute()
        rev = sum(float(p["amount"]) for p in (payments.data or []))
        await update.message.reply_text(f"Active VIPs: {active.count or 0}\nTotal Revenue: KSh {rev:,.2f}")

    async def grant(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id != ADMIN_ID:
            return
        if len(context.args) != 2:
            await update.message.reply_text("Usage: /grant <telegram_user_id> <days>")
            return
        uid, days = int(context.args[0]), int(context.args[1])
        now = datetime.now(timezone.utc)
        exp = now + timedelta(days=days)
        invite = await context.bot.create_chat_invite_link(chat_id=VIP_CHANNEL_ID, member_limit=1, name=f"GRANT_{uid}")
        supabase.table("subscribers").upsert({
            "telegram_user_id": uid,
            "status": "active",
            "current_plan": f"Admin Grant ({days}d)",
            "expires_at": exp.isoformat(),
            "invite_link": invite.invite_link,
            "updated_at": now.isoformat(),
        }, on_conflict="telegram_user_id").execute()
        await update.message.reply_text(f"Granted {days}d VIP to {uid}.\nInvite: {invite.invite_link}")

    from telegram.ext import CommandHandler
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("grant", grant))
    app.job_queue.run_repeating(check_expired, interval=3600, first=10)
