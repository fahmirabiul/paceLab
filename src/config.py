import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    gemini_api_key: str
    gemini_model: str
    supabase_url: str
    supabase_key: str
    encryption_key: str


def load_settings() -> Settings:
    """Load and validate required environment variables."""
    required = {
        "TELEGRAM_BOT_TOKEN": os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        "GEMINI_API_KEY": os.getenv("GEMINI_API_KEY", "").strip(),
        "SUPABASE_URL": os.getenv("SUPABASE_URL", "").strip(),
        "SUPABASE_KEY": os.getenv("SUPABASE_KEY", "").strip(),
        "ENCRYPTION_KEY": os.getenv("ENCRYPTION_KEY", "").strip(),
    }
    missing = [k for k, v in required.items() if not v]
    if missing:
        raise ValueError(f"Missing required .env variables: {', '.join(missing)}")

    return Settings(
        telegram_bot_token=required["TELEGRAM_BOT_TOKEN"],
        gemini_api_key=required["GEMINI_API_KEY"],
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        or "gemini-3.5-flash-lite",
        supabase_url=required["SUPABASE_URL"],
        supabase_key=required["SUPABASE_KEY"],
        encryption_key=required["ENCRYPTION_KEY"],
    )
