import os
import re
import asyncio
import logging
import sqlite3
import warnings
from pathlib import Path

from telegram import Update, ReplyKeyboardRemove
from telegram.warnings import PTBUserWarning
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

warnings.filterwarnings("ignore", category=PTBUserWarning)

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
            if getattr(client, "is_connected", None):
                res = client.is_connected()
                if asyncio.iscoroutine(res):
                    res = await res
                if res:
                    await client.disconnect()
            else:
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
        "Telegram Session Generator.\n"
        "Session generate hokar direct aapke Saved Messages mein send ho jayega.\n\n"
        "Commands:\n"
        "/generate - Session generate karein\n"
        "/telethon - Telethon StringSession\n"
        "/pyrogram - Pyrogram v2 String Session\n"
        "/cancel - Process cancel karein"
    )


async def start_generate(update: Update, context: ContextTypes.DEFAULT_TYPE, forced_type: str = None):
    await cleanup_client(context)
    save_user(update.effective_user)

    if forced_type:
        context.user_data["session_type"] = forced_type
        return await proceed_after_type(update, context)

    await update.effective_message.reply_text(
        "Kaunsa session chahiye?\n"
        "1 - Telethon StringSession\n"
        "2 - Pyrogram v2 String Session\n\n"
        "Cancel ke liye /cancel bhejein."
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
        await update.effective_message.reply_text("1 ya 2 bhejein, ya /cancel karein.")
        return CHOOSE_TYPE

    return await proceed_after_type(update, context)


async def proceed_after_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if DEFAULT_API_ID.isdigit() and DEFAULT_API_HASH:
        context.user_data["api_id"] = int(DEFAULT_API_ID)
        context.user_data["api_hash"] = DEFAULT_API_HASH
        await update.effective_message.reply_text(
            "Phone number country code ke saath bhejein (jaise +919876543210):"
        )
        return ASK_PHONE

    await update.effective_message.reply_text("API_ID bhejein:")
    return ASK_API_ID


async def receive_api_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.effective_message.text or "").strip()
    if not text.isdigit():
        await update.effective_message.reply_text("API_ID numbers mein hona chahiye. Dobara bhejein:")
        return ASK_API_ID
    context.user_data["api_id"] = int(text)
    await update.effective_message.reply_text("API_HASH bhejein:")
    return ASK_API_HASH


async def receive_api_hash(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.effective_message.text or "").strip()
    if len(text) < 10:
        await update.effective_message.reply_text("Invalid API_HASH. Dobara bhejein:")
        return ASK_API_HASH
    context.user_data["api_hash"] = text
    await update.effective_message.reply_text(
        "Phone number country code ke saath bhejein (jaise +919876543210):"
    )
    return ASK_PHONE


async def receive_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw_phone = (update.effective_message.text or "").strip()
    phone = re.sub(r"[\s\-()]", "", raw_phone)
    if not phone.startswith("+") or not phone[1:].isdigit() or len(phone) < 8:
        await update.effective_message.reply_text(
            "Galat number. Country code ke saath bhejein (jaise +919876543210):"
        )
        return ASK_PHONE

    context.user_data["phone"] = phone
    session_type = context.user_data["session_type"]
    api_id = context.user_data["api_id"]
    api_hash = context.user_data["api_hash"]

    status_msg = await update.effective_message.reply_text("OTP request bheji ja rahi hai...")

    try:
        if session_type == "telethon":
            client = TelegramClient(StringSession(), api_id, api_hash)
            await asyncio.wait_for(client.connect(), timeout=20)
            sent = await asyncio.wait_for(client.send_code_request(phone), timeout=25)
        else:
            client = PyroClient(
                name=f"gen_{update.effective_user.id}_{os.getpid()}",
                api_id=api_id,
                api_hash=api_hash,
                in_memory=True,
                no_updates=True,
            )
            await asyncio.wait_for(client.connect(), timeout=20)
            sent = await asyncio.wait_for(client.send_code(phone), timeout=25)

        context.user_data["client"] = client
        context.user_data["phone_code_hash"] = sent.phone_code_hash

        await status_msg.edit_text(
            "OTP bhej diya gaya hai.\n"
            "Apna OTP manual enter karein (jaise: 1 2 3 4 5 ya 12345):"
        )
        return ASK_OTP

    except asyncio.TimeoutError:
        await cleanup_client(context)
        await status_msg.edit_text("Telegram server timeout. /generate se dobara try karein.")
        return ConversationHandler.END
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
        await status_msg.edit_text(f"FloodWait: {wait_sec}s baad try karein.")
        return ConversationHandler.END
    except Exception as e:
        logging.exception("Error while sending OTP")
        await cleanup_client(context)
        await status_msg.edit_text(f"Error: {type(e).__name__}: {e}")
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

    saved_msg = (
        f"{label}\n\n"
        f"`{session_string}`\n\n"
        "Kisi ke saath share na karein."
    )

    try:
        if session_type == "telethon":
            await client.send_message("me", saved_msg, parse_mode="md")
        else:
            await client.send_message("me", saved_msg)
        saved_ok = True
    except Exception as e:
        logging.error(f"Saved Messages send failed: {e}")
        saved_ok = False

    await cleanup_client(context)

    if saved_ok:
        await update.effective_message.reply_text(
            f"Done. {label} aapke Saved Messages mein bhej diya gaya hai."
        )
    else:
        await update.effective_message.reply_text(
            f"Saved Messages mein send nahi ho paya. {label}:\n\n`{session_string}`",
            parse_mode="Markdown",
        )


async def receive_otp(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw_otp = (update.effective_message.text or "").strip()
    otp = re.sub(r"\D", "", raw_otp)
    if not otp:
        await update.effective_message.reply_text("OTP manual enter karein (jaise 1 2 3 4 5):")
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
                await update.effective_message.reply_text("2FA password bhejein:")
                return ASK_2FA
        else:
            try:
                await client.sign_in(phone, phone_code_hash, otp)
            except SessionPasswordNeeded:
                await update.effective_message.reply_text("2FA password bhejein:")
                return ASK_2FA

        await finalize_and_send(update, context)
        return ConversationHandler.END

    except (PhoneCodeInvalidError, PhoneCodeInvalid):
        await update.effective_message.reply_text("OTP galat hai. Dobara sahi OTP bhejein:")
        return ASK_OTP
    except (PhoneCodeExpiredError, PhoneCodeExpired):
        await cleanup_client(context)
        await update.effective_message.reply_text("OTP expire ho gaya. /generate se dobara start karein.")
        return ConversationHandler.END
    except Exception as e:
        await cleanup_client(context)
        await update.effective_message.reply_text(f"Login failed: {type(e).__name__}: {e}")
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
        await update.effective_message.reply_text("2FA password galat hai. Dobara bhejein:")
        return ASK_2FA
    except Exception as e:
        await cleanup_client(context)
        await update.effective_message.reply_text(f"2FA failed: {type(e).__name__}: {e}")
        return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await cleanup_client(context)
    await update.effective_message.reply_text(
        "Cancelled. /generate se dobara start karein.",
        reply_markup=ReplyKeyboardRemove(),
    )
    return ConversationHandler.END


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not ADMIN_ID or update.effective_user.id != ADMIN_ID:
        return
    await update.effective_message.reply_text(f"Total users: {total_users()}")


async def broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not ADMIN_ID or update.effective_user.id != ADMIN_ID:
        return
    if not update.effective_message.reply_to_message:
        await update.effective_message.reply_text("Message par reply karke /broadcast bhejein.")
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

    await update.effective_message.reply_text(f"Broadcast done.\nSent: {sent}\nFailed: {failed}")


def main():
    if not BOT_TOKEN:
        raise SystemExit("BOT_TOKEN set karein.")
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
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            CommandHandler("start", start),
        ],
        allow_reentry=True,
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(conv_handler)
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("broadcast", broadcast))

    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()