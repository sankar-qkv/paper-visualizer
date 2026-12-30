import os
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.model_files import ONLINE_FOLDER

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Another file, for example .env.online, when a command on this PC should work with the app online.
ENV_FILE = PROJECT_ROOT / os.environ.get("PAPERMOTION_ENV", ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    # Online there are no workers, no Redis and no Qdrant, and the limits are lower. Vercel sets VERCEL by itself.
    online: bool = Field(default_factory=lambda: "VERCEL" in os.environ)
    # Vercel sends this when it does the daily work. Empty: the daily work is refused.
    cron_secret: SecretStr | None = None
    # The account that everybody shares who presses "Try the demo". Empty: there is no demo.
    demo_email: str | None = None

    database_url: str

    s3_endpoint_url: str
    s3_access_key: str
    s3_secret_key: str
    s3_bucket: str
    s3_region: str = "us-east-1"

    redis_url: str = "redis://127.0.0.1:6379/0"

    qdrant_url: str = "http://127.0.0.1:6333"
    # Named after the model: numbers from two different models cannot be compared.
    qdrant_collection: str = "chunks-bge-small-en-v1.5"
    # Outside the project, so OneDrive and Git leave it alone.
    model_folder: Path = (
        ONLINE_FOLDER if "VERCEL" in os.environ else Path.home() / ".cache" / "papermotion-models" / "bge-small-en-v1.5"
    )

    # Writes the answers. Without a key, everything else still works.
    gemini_api_key: SecretStr | None = None  # SecretStr hides the value if settings are ever printed
    # The journey test puts its own stand-in here. The key is sent to this address, so only change it for tests.
    gemini_url: str = "https://generativelanguage.googleapis.com"
    # The bigger Flash models were often too busy on the free tier. This one answered every time.
    gemini_model: str = "gemini-3.5-flash-lite"
    # Writes Manim code. Better at it, but the free tier allows only 20 requests a day.
    gemini_code_model: str = "gemini-3.6-flash"

    @field_validator("database_url")
    @classmethod
    def name_the_driver(cls, url: str) -> str:
        """Supabase shows the address without the name of our database package."""
        return url.replace("postgresql://", "postgresql+psycopg://", 1)


settings = Settings()
