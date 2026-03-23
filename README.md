# sunset-alert-bot

Sends a Telegram alert when weather conditions predict a good sunset in the next 7 days.
Runs on GitHub Actions (3x daily) using [Open-Meteo](https://open-meteo.com/) forecast data.

## Setup

1. Create a Telegram bot via [@BotFather](https://t.me/BotFather)
2. Get your chat ID (DM [@userinfobot](https://t.me/userinfobot))
3. Set repo secrets: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
4. Set repo variables: `LAT`, `LON`, `TIMEZONE`, `THRESHOLD` (score 0-100, default 70)

## Local dev

```
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## How scoring works

Sunset quality is scored 0-100 based on cloud layering, humidity, visibility,
precipitation, and wind. The algorithm favors clear low-level skies with
mid/high cloud texture — conditions that produce colorful sunsets.
