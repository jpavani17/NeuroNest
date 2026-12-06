import os
from pathlib import Path
from dotenv import load_dotenv

# Base directory is backend/
BASE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BASE_DIR.parent

# Load environment variables from root .env and backend/.env if present
load_dotenv(ROOT_DIR / ".env")
load_dotenv(BASE_DIR / ".env", override=True)


class Settings:
    """Application settings loaded from environment variables."""

    APP_NAME: str = "Hyundai Automotive Assistant"
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_CHAT_MODEL: str = os.getenv("GEMINI_CHAT_MODEL", "gemini-3.5-flash-lite").strip()
    GEMINI_EMBED_MODEL: str = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001").strip()

    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "dev-secret-change-me-in-production")
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))

    DATABASE_URL: str = os.getenv(
        "DATABASE_URL", f"sqlite:///{(BASE_DIR / 'hyundai_assistant.db').as_posix()}"
    )

    CORS_ORIGINS: list[str] = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    ]

    UPLOAD_DIR: Path = BASE_DIR / "uploads"
    VECTOR_STORE_DIR: Path = BASE_DIR / "vector_store"
    MAX_UPLOAD_SIZE_BYTES: int = 25 * 1024 * 1024  # 25 MB per PDF

    def get_gemini_api_key(self) -> str:
        """Return GEMINI_API_KEY, reloading .env if it is unset or still the placeholder."""
        key = (self.GEMINI_API_KEY or "").strip()
        if key and key != "your_gemini_api_key_here":
            return key
        for env_path in (BASE_DIR / ".env", ROOT_DIR / ".env"):
            if env_path.exists():
                load_dotenv(env_path, override=True)
        refreshed = os.getenv("GEMINI_API_KEY", "").strip()
        if refreshed and refreshed != "your_gemini_api_key_here":
            self.GEMINI_API_KEY = refreshed
            return refreshed
        return ""


settings = Settings()
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
settings.VECTOR_STORE_DIR.mkdir(parents=True, exist_ok=True)
