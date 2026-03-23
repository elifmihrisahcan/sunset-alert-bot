"""Quick diagnostic for Telegram bot + chat setup."""

import os
import sys
import requests

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")


def check_token():
    """Verify the bot token is valid via getMe."""
    print("1. Checking bot token (getMe)...")
    if not BOT_TOKEN:
        print("   FAIL: TELEGRAM_BOT_TOKEN is empty/unset")
        return False

    r = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getMe", timeout=10)
    if r.ok:
        bot = r.json()["result"]
        print(f"   OK: bot @{bot['username']} (id: {bot['id']})")
        return True

    print(f"   FAIL: {r.status_code} — {r.text}")
    return False


def check_chat():
    """Verify the chat ID is reachable via getChat."""
    print("2. Checking chat ID (getChat)...")
    if not CHAT_ID:
        print("   FAIL: TELEGRAM_CHAT_ID is empty/unset")
        return False

    r = requests.get(
        f"https://api.telegram.org/bot{BOT_TOKEN}/getChat",
        params={"chat_id": CHAT_ID},
        timeout=10,
    )
    if r.ok:
        chat = r.json()["result"]
        chat_type = chat.get("type", "?")
        title = chat.get("title") or chat.get("first_name") or "?"
        print(f"   OK: {chat_type} chat — \"{title}\" (id: {chat['id']})")
        return True

    print(f"   FAIL: {r.status_code} — {r.text}")
    return False


def check_send():
    """Try sending a test message."""
    print("3. Sending test message (sendMessage)...")
    r = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        json={
            "chat_id": CHAT_ID,
            "text": "test from sunset-alert-bot diagnostics",
            "disable_web_page_preview": True,
        },
        timeout=10,
    )
    if r.ok:
        print("   OK: message sent successfully")
        return True

    body = (
        r.json()
        if r.headers.get("content-type", "").startswith("application/json")
        else {}
    )
    desc = body.get("description", r.text)
    print(f"   FAIL: {r.status_code} — {desc}")
    return False


if __name__ == "__main__":
    token_ok = check_token()
    chat_ok = check_chat() if token_ok else False
    send_ok = check_send() if (token_ok and chat_ok) else False

    print()
    if send_ok:
        print("All good — Telegram setup is working. Bug is elsewhere.")
    elif token_ok and chat_ok:
        print(
            "Token and chat are valid but sendMessage fails. Likely a permissions issue."
        )
    elif token_ok:
        print("Token is valid but chat ID is bad. Update TELEGRAM_CHAT_ID.")
    else:
        print("Bot token is invalid. Regenerate it via @BotFather.")

    sys.exit(0 if send_ok else 1)
