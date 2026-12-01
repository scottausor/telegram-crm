"""Configuration loaded from .env next to this file."""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
DIGEST_HOUR = int(os.getenv("DIGEST_HOUR", "8"))
REMINDER_CHECK_MINUTES = int(os.getenv("REMINDER_CHECK_MINUTES", "5"))
WEB_PORT = int(os.getenv("WEB_PORT", "8090"))
DB_PATH = BASE_DIR / "crm.db"


def require_token() -> None:
    if not BOT_TOKEN or "your-token-here" in BOT_TOKEN:
        sys.exit(
            "No bot token configured.\n"
            "1. Open Telegram, talk to @BotFather, send /newbot and follow the steps.\n"
            "2. Copy .env.example to .env and paste the token into BOT_TOKEN.\n"
            "3. Run this again."
        )
