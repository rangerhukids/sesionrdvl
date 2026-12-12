"""Generate a Telegram user session locally; never sends it to this bot/server."""
import asyncio
import getpass
import sys


def read_api_details():
    print("\nUse your own API credentials from Telegram's official developer portal.")
    api_id_raw = input("API ID: ").strip()
    api_hash = getpass.getpass("API Hash (hidden): ").strip()
    phone = input("Phone number with country code (e.g. +91...): ").strip()
    if not api_id_raw.isdigit() or not api_hash or not phone.startswith("+"):
        raise ValueError("Invalid API ID, API Hash or phone number format.")
    return int(api_id_raw), api_hash, phone


def save_choice():
    print("\nSECURITY WARNING:")
    print("A session string can give access to your Telegram account.")
    print("Saving it in Saved Messages stores it in Telegram cloud; anyone who")
    print("gets access to your Telegram account may be able to retrieve it.")
    answer = input("Send the session to YOUR Saved Messages? Type SAVE to confirm: ").strip()
    return answer == "SAVE"


def generate_telethon(api_id, api_hash, phone):
    from telethon.sync import TelegramClient
    from telethon.sessions import StringSession
    from telethon.errors import SessionPasswordNeededError

    client = TelegramClient(StringSession(), api_id, api_hash)
    try:
        client.connect()
        if not client.is_user_authorized():
            sent = client.send_code_request(phone)
            code = getpass.getpass("Telegram login code (hidden): ").strip()
            try:
                client.sign_in(phone=phone, code=code, phone_code_hash=sent.phone_code_hash)
            except SessionPasswordNeededError:
                password = getpass.getpass("Telegram 2-step verification password (hidden): ")
                client.sign_in(password=password)

        session_string = client.session.save()
        print("\nTelethon StringSession generated locally.")
        if save_choice():
            client.send_message("me", "Your Telethon StringSession (keep this private):\n\n" + session_string)
            print("Saved to your Telegram Saved Messages.")
        else:
            print("Not sent to Saved Messages.")
        print("\nSESSION STRING (keep private):\n" + session_string)
        print("\nNever share this string with anyone or paste it into a bot.")
    finally:
        client.disconnect()


async def generate_pyrogram(api_id, api_hash, phone):
    from pyrogram import Client
    from pyrogram.errors import SessionPasswordNeeded

    client = Client(
        name="local_session_generator",
        api_id=api_id,
        api_hash=api_hash,
        in_memory=True,
        no_updates=True,
    )
    try:
        await client.connect()
        sent = await client.send_code(phone)
        code = getpass.getpass("Telegram login code (hidden): ").strip()
        try:
            await client.sign_in(phone, sent.phone_code_hash, code)
        except SessionPasswordNeeded:
            password = getpass.getpass("Telegram 2-step verification password (hidden): ")
            await client.check_password(password)

        session_string = await client.export_session_string()
        print("\nPyrogram v2 String Session generated locally.")
        if save_choice():
            await client.send_message("me", "Your Pyrogram v2 String Session (keep this private):\n\n" + session_string)
            print("Saved to your Telegram Saved Messages.")
        else:
            print("Not sent to Saved Messages.")
        print("\nSESSION STRING (keep private):\n" + session_string)
        print("\nNever share this string with anyone or paste it into a bot.")
    finally:
        await client.disconnect()


def main():
    print("=" * 58)
    print("LOCAL TELEGRAM SESSION GENERATOR")
    print("Your API credentials and session are handled on this device.")
    print("The generator bot/server does not receive them.")
    print("=" * 58)
    print("1. Telethon StringSession")
    print("2. Pyrogram v2 String Session")
    choice = input("Choose 1 or 2: ").strip()
    if choice not in {"1", "2"}:
        print("Invalid choice.")
        sys.exit(1)
    try:
        api_id, api_hash, phone = read_api_details()
        if choice == "1":
            generate_telethon(api_id, api_hash, phone)
        else:
            asyncio.run(generate_pyrogram(api_id, api_hash, phone))
    except KeyboardInterrupt:
        print("\nCancelled.")
    except Exception as exc:
        print(f"\nGeneration failed: {type(exc).__name__}: {exc}")
        print("Check your credentials, network connection and Telegram prompts.")


if __name__ == "__main__":
    main()
