import os
import uuid
import logging
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from datetime import datetime, timedelta, timezone
import requests
from dotenv import load_dotenv
from supabase import create_client, Client
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

load_dotenv(override=True)

from admin_tasks import register_admin_and_jobs
from ai_helper import generate_ai_reply, register_ai_handlers

BOT_TOKEN = os.getenv("BOT_TOKEN")
VIP_CHANNEL_ID = int(os.getenv("VIP_CHANNEL_ID"))
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_SECRET_KEY") or os.getenv("SUPABASE_KEY")
PAYSTACK_SECRET_KEY = os.getenv("PAYSTACK_SECRET_KEY")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

def upsert_subscriber(user):
    supabase.table("subscribers").upsert({
        "telegram_user_id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }, on_conflict="telegram_user_id").execute()

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    upsert_subscriber(user)
    kb = [[InlineKeyboardButton("View VIP Plans", callback_data="show_plans")], [InlineKeyboardButton("My Subscription Status", callback_data="my_status")]]
    await update.message.reply_text(f"Welcome to Pulse Bot, {user.first_name}!\nYour gateway to *Pulse Pro*.", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def send_plans(chat_id: int, context: ContextTypes.DEFAULT_TYPE):
    plans = supabase.table("plans").select("*").eq("is_active", True).order("price").execute().data or []
    kb = [[InlineKeyboardButton(f"{p['name']} (KSh {int(p['price'])})", callback_data=f"select_plan:{p['code']}")] for p in plans]
    text = "*PULSE PRO MEMBERSHIPS*\n\n" + "\n".join(f"• *{p['name']}* — KSh {int(p['price'])}" for p in plans)
    await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def plans_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    upsert_subscriber(update.effective_user)
    await send_plans(update.effective_chat.id, context)

async def status_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    res = supabase.table("subscribers").select("*").eq("telegram_user_id", update.effective_user.id).execute().data
    sub = res[0] if res else None
    if not sub or sub["status"] != "active":
        await update.message.reply_text("No active Pulse Pro subscription. Use /plans to join.")
        return
    await update.message.reply_text(f"Status: *ACTIVE*\nPlan: *{sub['current_plan']}*\nExpires: `{sub['expires_at']}`", parse_mode="Markdown")

async def callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.data == "show_plans":
        await send_plans(q.message.chat_id, context)
    elif q.data == "my_status":
        res = supabase.table("subscribers").select("*").eq("telegram_user_id", q.from_user.id).execute().data
        sub = res[0] if res else None
        msg = f"Status: *ACTIVE*\nPlan: *{sub['current_plan']}*\nExpires: `{sub['expires_at']}`" if sub and sub["status"] == "active" else "Status: *INACTIVE*. Tap /plans to subscribe."
        await q.message.reply_text(msg, parse_mode="Markdown")
    elif q.data.startswith("select_plan:"):
        context.user_data["pending_plan"] = q.data.split(":", 1)[1]
        await q.message.reply_text("Reply with your *email address* to generate your Paystack payment link:", parse_mode="Markdown")
    elif q.data.startswith("verify:"):
        await verify_payment(q, context, q.data.split(":", 1)[1])

async def email_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    plan_code = context.user_data.get("pending_plan")
    if not plan_code:
        user = update.effective_user
        res = supabase.table("subscribers").select("status").eq("telegram_user_id", user.id).execute().data
        is_vip = bool(res and res[0]["status"] == "active")
        reply = await generate_ai_reply(update.message.text.strip(), is_vip=is_vip)
        await update.message.reply_text(reply)
        return
    email = update.message.text.strip()
    if "@" not in email or "." not in email:
        await update.message.reply_text("Please enter a valid email address:")
        return
    user = update.effective_user
    upsert_subscriber(user)
    plan = supabase.table("plans").select("*").eq("code", plan_code).single().execute().data
    ref = f"PULSE_{user.id}_{uuid.uuid4().hex[:8].upper()}"
    url = "https://" + "api.paystack.co/transaction/initialize"
    res = requests.post(url, headers={"Authorization": f"Bearer {PAYSTACK_SECRET_KEY}"}, json={"email": email, "amount": int(float(plan["price"]) * 100), "currency": plan["currency"], "reference": ref}, timeout=15).json()
    if not res.get("status"):
        await update.message.reply_text(f"Paystack error: {res.get('message')}")
        return
    supabase.table("payments").insert({"telegram_user_id": user.id, "plan_code": plan_code, "amount": plan["price"], "currency": plan["currency"], "provider": "paystack", "reference": ref, "status": "pending"}).execute()
    context.user_data.pop("pending_plan", None)
    kb = [[InlineKeyboardButton("Pay Now (M-Pesa / Card)", url=res["data"]["authorization_url"])], [InlineKeyboardButton("I Have Paid — Verify Payment", callback_data=f"verify:{ref}")]]
    await update.message.reply_text(f"*{plan['name']}* — KSh {int(plan['price'])}\nRef: `{ref}`", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def verify_payment(q, context: ContextTypes.DEFAULT_TYPE, ref: str):
    pay = supabase.table("payments").select("*").eq("reference", ref).single().execute().data
    if not pay:
        await q.message.reply_text("Reference not found.")
        return
    if pay["status"] == "completed":
        sub = supabase.table("subscribers").select("invite_link").eq("telegram_user_id", pay["telegram_user_id"]).single().execute().data
        await q.message.reply_text(f"Already verified! Invite link: {sub.get('invite_link')}")
        return
    url = "https://" + f"api.paystack.co/transaction/verify/{ref}"
    res = requests.get(url, headers={"Authorization": f"Bearer {PAYSTACK_SECRET_KEY}"}, timeout=15).json()
    if not res.get("status") or res["data"].get("status") != "success":
        await q.message.reply_text("Payment not confirmed yet. Complete payment first, then tap Verify again.")
        return
    plan = supabase.table("plans").select("*").eq("code", pay["plan_code"]).single().execute().data
    now = datetime.now(timezone.utc)
    exp = now + timedelta(days=plan["duration_days"])
    invite = await context.bot.create_chat_invite_link(chat_id=VIP_CHANNEL_ID, member_limit=1, name=f"VIP_{pay['telegram_user_id']}")
    supabase.table("payments").update({"status": "completed", "paid_at": now.isoformat()}).eq("reference", ref).execute()
    supabase.table("subscribers").update({"status": "active", "current_plan": plan["name"], "expires_at": exp.isoformat(), "invite_link": invite.invite_link, "updated_at": now.isoformat()}).eq("telegram_user_id", pay["telegram_user_id"]).execute()
    await q.message.reply_text(f"Payment confirmed! Welcome to *{plan['name']}*.\nLink: {invite.invite_link}", parse_mode="Markdown")

class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"PulseBot is alive!")

def run_health_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    server.serve_forever()

def main():
    threading.Thread(target=run_health_server, daemon=True).start()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("plans", plans_cmd))
    app.add_handler(CommandHandler("status", status_cmd))
    app.add_handler(CallbackQueryHandler(callbacks))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, email_input))
    register_admin_and_jobs(app, supabase)
    register_ai_handlers(app, supabase)
    logging.info("Pulse Bot is running...")
    app.run_polling()

if __name__ == "__main__":
    main()