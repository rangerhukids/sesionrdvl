import os
import re
import asyncio
import logging
import sqlite3
from pathlib import Path

from telegram import Update, ReplyKeyboardRemove
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.errors import (
    SessionPasswordNeededError,
    PhoneCodeInvalidError,
    PhoneCodeExpiredError,
    PasswordHashInvalidError,
    FloodWaitError,
    ApiIdInvalidError,
    PhoneNumberInvalidError,
)

from pyrogram import Client as PyroClient
from pyrogram.errors import (
    SessionPasswordNeeded,
    PhoneCodeInvalid,
    PhoneCodeExpired,
    PasswordHashInvalid,
    FloodWait,
    ApiIdInvalid,
    PhoneNumberInvalid,
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0)
DEFAULT_API_ID = os.getenv("API_ID", "").strip()
DEFAULT_API_HASH = os.getenv("API_HASH", "").strip()
DB_PATH = Path(os.getenv("DB_PATH", "users.sqlite3"))

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("telethon").setLevel(logging.WARNING)
logging.getLogger("pyrogram").setLevel(logging.WARNING)

CHOOSE_TYPE, ASK_API_ID, ASK_API_HASH, ASK_PHONE, ASK_OTP, ASK_2FA = range(6)
TIMEOUT_SECONDS = 180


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
    if not user:
        return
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


async def cleanup_client(context: ContextTypes.DEFAULT_TYPE):
    client = context.user_data.get("client")
    if client:
        try:
            await client.disconnect()
        except Exception:
            pass
    context.user_data.clear()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await cleanup_client(context)
    user = update.effective_user
    save_user(user)
    await update.effective_message.reply_text(
        f"Hi {user.first_name or 'there'}!\n\n"
        "Main ek automatic Telegram Session Generator Bot hoon.\n"
        "Sirf 1 minute mein aapka session generate hokar direct aapke "
        "Telegram Saved Messages mein send ho jayega.\n\n"
        "Commands:\n"
        "/generate - Naya session generate karein\n"
        "/telethon - Direct Telethon session banayein\n"
        "/pyrogram - Direct Pyrogram v2 session banayein\n"
        "/cancel - Current process cancel karein"
    )


async def start_generate(update: Update, context: ContextTypes.DEFAULT_TYPE, forced_type: str = None):
    await cleanup_client(context)
    save_user(update.effective_user)

    if forced_type:
        context.user_data["session_type"] = forced_type
        return await proceed_after_type(update, context)

    await update.effective_message.reply_text(
        "Kaunsa session generate karna hai? Reply karein:\n\n"
        "1 - Telethon StringSession\n"
        "2 - Pyrogram v2 String Session\n\n"
        "(Cancel karne ke liye /cancel bhejein)"
    )
    return CHOOSE_TYPE


async def cmd_generate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await start_generate(update, context, forced_type=None)


async def cmd_telethon(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await start_generate(update, context, forced_type="telethon")


async def cmd_pyrogram(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await start_generate(update, context, forced_type="pyrogram")


async def choose_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.effective_message.text or "").strip().lower()
    if text in {"1", "telethon", "t"}:
        context.user_data["session_type"] = "telethon"
    elif text in {"2", "pyrogram", "p"}:
        context.user_data["session_type"] = "pyrogram"
    else:
        await update.effective_message.reply_text(
            "Galat option. Sirf 1 (Telethon) ya 2 (Pyrogram) bhejein, ya /cancel karein."
        )
        return CHOOSE_TYPE

    return await proceed_after_type(update, context)


async def proceed_after_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if DEFAULT_API_ID.isdigit() and DEFAULT_API_HASH:
        context.user_data["api_id"] = int(DEFAULT_API_ID)
        context.user_data["api_hash"] = DEFAULT_API_HASH
        await update.effective_message.reply_text(
            f"Selected: {context.user_data['session_type'].upper()}\n\n"
            "Apna Telegram phone number country code ke saath bhejein (jaise +919876543210):"
        )
        return ASK_PHONE

    await update.effective_message.reply_text(
        f"Selected: {context.user_data['session_type'].upper()}\n\n"
        "Apna API_ID bhejein (my.telegram.org se):"
    )
    return ASK_API_ID


async def receive_api_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.effective_message.text or "").strip()
    if not text.isdigit():
        await update.effective_message.reply_text("API_ID sirf numbers mein hota hai. Dobara bhejein:")
        return ASK_API_ID
    context.user_data["api_id"] = int(text)
    await update.effective_message.reply_text("Ab apna API_HASH bhejein:")
    return ASK_API_HASH


async def receive_api_hash(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.effective_message.text or "").strip()
    if len(text) < 10:
        await update.effective_message.reply_text("Invalid API_HASH. Sahi API_HASH bhejein:")
        return ASK_API_HASH
    context.user_data["api_hash"] = text
    await update.effective_message.reply_text(
        "Apna phone number country code ke saath bhejein (example: +919876543210):"
    )
    return ASK_PHONE


async def receive_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw_phone = (update.effective_message.text or "").strip()
    phone = re.sub(r"[\s\-()]", "", raw_phone)
    if not phone.startswith("+") or not phone[1:].isdigit() or len(phone) < 8:
        await update.effective_message.reply_text(
            "Phone number galat format mein hai. Country code ke saath bhejein (jaise +919876543210):"
        )
        return ASK_PHONE

    context.user_data["phone"] = phone
    session_type = context.user_data["session_type"]
    api_id = context.user_data["api_id"]
    api_hash = context.user_data["api_hash"]

    status_msg = await update.effective_message.reply_text("OTP bheja ja raha hai, thoda wait karein...")

    try:
        if session_type == "telethon":
            client = TelegramClient(StringSession(), api_id, api_hash)
            await client.connect()
            sent = await client.send_code_request(phone)
            context.user_data["client"] = client
            context.user_data["phone_code_hash"] = sent.phone_code_hash
        else:
            client = PyroClient(
                name=f"gen_{update.effective_user.id}",
                api_id=api_id,
                api_hash=api_hash,
                in_memory=True,
                no_updates=True,
            )
            await client.connect()
            sent = await client.send_code(phone)
            context.user_data["client"] = client
            context.user_data["phone_code_hash"] = sent.phone_code_hash

        await status_msg.edit_text(
            "Telegram par OTP bhej diya gaya hai.\n\n"
            "OTP enter karein (security ke liye digits ke beech space de sakte hain, jaise: 1 2 3 4 5):"
        )
        return ASK_OTP

    except (ApiIdInvalidError, ApiIdInvalid):
        await cleanup_client(context)
        await status_msg.edit_text("API_ID ya API_HASH invalid hai. /generate se dobara try karein.")
        return ConversationHandler.END
    except (PhoneNumberInvalidError, PhoneNumberInvalid):
        await cleanup_client(context)
        await status_msg.edit_text("Phone number invalid hai. /generate se dobara try karein.")
        return ConversationHandler.END
    except (FloodWaitError, FloodWait) as e:
        wait_sec = getattr(e, "seconds", getattr(e, "value", 60))
        await cleanup_client(context)
        await status_msg.edit_text(f"Telegram FloodWait: {wait_sec} seconds baad try karein.")
        return ConversationHandler.END
    except Exception as e:
        await cleanup_client(context)
        await status_msg.edit_text(f"Error aaya: {type(e).__name__}: {e}\nDobara /generate karein.")
        return ConversationHandler.END


async def finalize_and_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    session_type = context.user_data["session_type"]
    client = context.user_data["client"]

    if session_type == "telethon":
        session_string = client.session.save()
        label = "Telethon StringSession"
    else:
        session_string = await client.export_session_string()
        label = "Pyrogram v2 String Session"

    msg_text = (
        f"Your {label} (Automatic Generated):\n\n"
        f"`{session_string}`\n\n"
        "Warning: Is session string ko kisi ke saath share na karein."
    )

    try:
        if session_type == "telethon":
            await client.send_message("me", msg_text, parse_mode="md")
        else:
            await client.send_message("me", msg_text)
        saved_ok = True
    except Exception as e:
        logging.error(f"Failed sending to Saved Messages: {e}")
        saved_ok = False

    await cleanup_client(context)

    if saved_ok:
        await update.effective_message.reply_text(
            f"Done! Aapka {label} automatically generate hokar aapke "
            "Telegram Saved Messages mein bhej diya gaya hai.\n\n"
            "Security ke liye chat mein session print nahi kiya gaya hai. Apna Saved Messages check karein."
        )
    else:
        await update.effective_message.reply_text(
            f"Session generate ho gaya lekin Saved Messages mein send nahi ho paya.\n"
            f"Aapka {label}:\n\n`{session_string}`",
            parse_mode="Markdown",
        )


async def receive_otp(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw_otp = (update.effective_message.text or "").strip()
    otp = re.sub(r"\D", "", raw_otp)
    if not otp:
        await update.effective_message.reply_text("Valid OTP bhejein (jaise 1 2 3 4 5):")
        return ASK_OTP

    session_type = context.user_data["session_type"]
    client = context.user_data["client"]
    phone = context.user_data["phone"]
    phone_code_hash = context.user_data["phone_code_hash"]

    try:
        if session_type == "telethon":
            try:
                await client.sign_in(phone=phone, code=otp, phone_code_hash=phone_code_hash)
            except SessionPasswordNeededError:
                await update.effective_message.reply_text(
                    "Two-Step Verification (2FA) password on hai.\nApna 2FA password bhejein:"
                )
                return ASK_2FA
        else:
            try:
                await client.sign_in(phone, phone_code_hash, otp)
            except SessionPasswordNeeded:
                await update.effective_message.reply_text(
                    "Two-Step Verification (2FA) password on hai.\nApna 2FA password bhejein:"
                )
                return ASK_2FA

        await finalize_and_send(update, context)
        return ConversationHandler.END

    except (PhoneCodeInvalidError, PhoneCodeInvalid):
        await update.effective_message.reply_text("OTP galat hai. Sahi OTP dobara bhejein:")
        return ASK_OTP
    except (PhoneCodeExpiredError, PhoneCodeExpired):
        await cleanup_client(context)
        await update.effective_message.reply_text("OTP expire ho gaya hai. /generate se dobara start karein.")
        return ConversationHandler.END
    except Exception as e:
        await cleanup_client(context)
        await update.effective_message.reply_text(f"Login failed: {type(e).__name__}: {e}\nDobara /generate karein.")
        return ConversationHandler.END


async def receive_2fa(update: Update, context: ContextTypes.DEFAULT_TYPE):
    password = (update.effective_message.text or "").strip()
    session_type = context.user_data["session_type"]
    client = context.user_data["client"]

    try:
        await update.effective_message.delete()
    except Exception:
        pass

    try:
        if session_type == "telethon":
            await client.sign_in(password=password)
        else:
            await client.check_password(password)

        await finalize_and_send(update, context)
        return ConversationHandler.END

    except (PasswordHashInvalidError, PasswordHashInvalid):
        await update.effective_message.reply_text("2FA password galat hai. Dobara sahi password bhejein:")
        return ASK_2FA
    except Exception as e:
        await cleanup_client(context)
        await update.effective_message.reply_text(f"2FA failed: {type(e).__name__}: {e}\nDobara /generate karein.")
        return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await cleanup_client(context)
    await update.effective_message.reply_text(
        "Process cancel kar diya gaya hai. Naya session banane ke liye /generate bhejein.",
        reply_markup=ReplyKeyboardRemove(),
    )
    return ConversationHandler.END


async def timeout_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await cleanup_client(context)
    if update and update.effective_message:
        await update.effective_message.reply_text(
            "Timeout! 3 minute tak koi reply nahi aaya. /generate se dobara start karein."
        )
    return ConversationHandler.END


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not ADMIN_ID or update.effective_user.id != ADMIN_ID:
        return
    await update.effective_message.reply_text(f"Total registered users: {total_users()}")


async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not ADMIN_ID or update.effective_user.id != ADMIN_ID:
        return
    if not update.effective_message.reply_to_message:
        await update.effective_message.reply_text(
            "Jis message ko broadcast karna hai us par reply karke /broadcast bhejein."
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
            await asyncio.sleep(0.05)
        except Exception:
            failed += 1

    await update.effective_message.reply_text(
        f"Broadcast complete.\nSent: {sent}\nFailed: {failed}"
    )


def main():
    if not BOT_TOKEN:
        raise SystemExit("Set BOT_TOKEN in Railway Variables.")
    init_db()

    app = Application.builder().token(BOT_TOKEN).build()

    conv_handler = ConversationHandler(
        entry_points=[
            CommandHandler("generate", cmd_generate),
            CommandHandler("telethon", cmd_telethon),
            CommandHandler("pyrogram", cmd_pyrogram),
        ],
        states={
            CHOOSE_TYPE: [MessageHandler(filters.TEXT & ~filters.COMMAND, choose_type)],
            ASK_API_ID: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_api_id)],
            ASK_API_HASH: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_api_hash)],
            ASK_PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_phone)],
            ASK_OTP: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_otp)],
            ASK_2FA: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_2fa)],
            ConversationHandler.TIMEOUT: [MessageHandler(filters.ALL, timeout_handler)],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            CommandHandler("start", start),
        ],
        conversation_timeout=TIMEOUT_SECONDS,
        allow_reentry=True,
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(conv_handler)
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("broadcast", broadcast))

    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()