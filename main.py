import os
import logging
import sqlite3
import zipfile
from pathlib import Path

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    ContextTypes
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0)
DB_PATH = Path(os.getenv("DB_PATH", "users.sqlite3"))
GENERATOR_PATH = Path(__file__).with_name("local_generator.py")
REQUIREMENTS_PATH = Path(__file__).with_name("requirements.txt")
BUNDLE_PATH = Path(__file__).with_name("user_generator_bundle.zip")

def ensure_bundle():
    with zipfile.ZipFile(BUNDLE_PATH, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(GENERATOR_PATH, arcname="local_generator.py")
        bundle.write(REQUIREMENTS_PATH, arcname="requirements.txt")

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO
)
# Avoid verbose library logs that might accidentally expose operational data.
logging.getLogger("httpx").setLevel(logging.WARNING)


def init_db():
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                joined_at TEXT DEFAULT CURRENT_TIMESTAMP,
                last_seen TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)


def save_user(user):
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT INTO users(user_id, username, first_name)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username=excluded.username,
                first_name=excluded.first_name,
                last_seen=CURRENT_TIMESTAMP
        """, (user.id, user.username or "", user.first_name or ""))


def total_users():
    with sqlite3.connect(DB_PATH) as db:
        return db.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def home_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📥 Get local generator", callback_data="generator")],
        [InlineKeyboardButton("📖 How it works", callback_data="help")],
        [InlineKeyboardButton("🔐 Security", callback_data="security")],
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    save_user(user)
    await update.effective_message.reply_text(
        f"Hi {user.first_name or 'there'}!\n\n"
        "This bot provides a local session generator for your own Telegram account.\n"
        "Your API credentials, OTP, 2FA password and session string are entered "
        "and kept on YOUR device. This bot never asks you to send them here.",
        reply_markup=home_keyboard()
    )


async def button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "generator":
        if not GENERATOR_PATH.is_file() or not REQUIREMENTS_PATH.is_file():
            await query.message.reply_text(
                "Generator file is missing from the deployment. "
                "Ask the bot administrator to redeploy the complete repository."
            )
            return
        ensure_bundle()
        with BUNDLE_PATH.open("rb") as package:
            await query.message.reply_document(
                document=package,
                filename="telegram_session_generator.zip",
                caption=(
                    "Extract this ZIP on your own trusted device. It contains the local generator "
                    "and requirements.txt. Your API credentials, OTP, 2FA password and session "
                    "are never sent to this bot. Saved Messages delivery is optional and requires "
                    "typing SAVE in the local script."
                )
            )
    elif query.data == "help":
        await query.message.reply_text(
            "1. Download and extract the generator ZIP.\n"
            "2. Install Python 3.10+ on your own trusted device.\n"
            "3. In the extracted folder run: pip install -r requirements.txt\n"
            "4. Run: python local_generator.py\n"
            "5. Choose Telethon or Pyrogram and follow the prompts.\n\n"
            "The bot does not receive your login code or session."
        )
    elif query.data == "security":
        await query.message.reply_text(
            "A session string is equivalent to account access. Keep it private.\n"
            "Do not paste it into chats, websites, support tickets or screenshots.\n"
            "If it is exposed, terminate that session from Telegram's Devices settings."
        )


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not ADMIN_ID or update.effective_user.id != ADMIN_ID:
        return
    await update.effective_message.reply_text(f"Total registered users: {total_users()}")


async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not ADMIN_ID or update.effective_user.id != ADMIN_ID:
        return
    if not update.effective_message.reply_to_message:
        await update.effective_message.reply_text(
            "Reply to the message you want to broadcast, then send /broadcast."
        )
        return

    source = update.effective_message.reply_to_message
    with sqlite3.connect(DB_PATH) as db:
        ids = [row[0] for row in db.execute("SELECT user_id FROM users").fetchall()]

    sent = 0
    failed = 0
    for user_id in ids:
        try:
            await source.copy(chat_id=user_id)
            sent += 1
        except Exception:
            failed += 1

    await update.effective_message.reply_text(
        f"Broadcast finished.\nSent: {sent}\nFailed: {failed}"
    )


def main():
    if not BOT_TOKEN:
        raise SystemExit("Set BOT_TOKEN in Railway Variables.")
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("broadcast", broadcast))
    app.add_handler(CallbackQueryHandler(button))
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
