import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
    ADMIN_USER_ID = int(os.getenv("ADMIN_USER_ID", "0"))
    HUGGINGFACE_API_KEY = os.getenv("HUGGINGFACE_API_KEY")
    DATABASE_URL = os.getenv("DATABASE_URL")

    @classmethod
    def validate(cls):
        if not cls.TELEGRAM_BOT_TOKEN:
            raise ValueError("TELEGRAM_BOT_TOKEN not found in .env file.")
        if not cls.DATABASE_URL:
            # Fallback for local dev if they still want sqlite, but Render will need this.
            print("Warning: DATABASE_URL not set. Falling back to local SQLite.")
            cls.DATABASE_URL = "sqlite:///mafia_bot.db"
        if not cls.HUGGINGFACE_API_KEY:
            print("Warning: HUGGINGFACE_API_KEY not set. AI Narrator will be disabled.")
        if cls.ADMIN_USER_ID == 0:
            print("Warning: ADMIN_USER_ID not set or invalid. Some commands may be restricted.")
