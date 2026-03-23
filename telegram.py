import requests


def send_message(token: str, chat_id: str, text: str) -> None:
    """Send a message via Telegram Bot API. Raises on failure."""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    r = requests.post(
        url,
        json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
        timeout=30,
    )
    r.raise_for_status()
