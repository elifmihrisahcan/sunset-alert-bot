import os
import sys

from sunset import fetch_forecast, find_best_sunset, format_alert
from telegram import send_message

LAT = float(os.environ["LAT"])
LON = float(os.environ["LON"])
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
THRESHOLD = int(os.environ.get("THRESHOLD", "70"))
TIMEZONE = os.environ.get("TIMEZONE", "Europe/Tallinn")


def main():
    data = fetch_forecast(LAT, LON, TIMEZONE)
    best = find_best_sunset(data, THRESHOLD)

    if best is None:
        print(f"No sunset scored above {THRESHOLD} in the next 7 days.")
        return

    msg = format_alert(best)
    print(msg)
    send_message(BOT_TOKEN, CHAT_ID, msg)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Fatal: {e}", file=sys.stderr)
        sys.exit(1)
