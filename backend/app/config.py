from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    database_url: str

    s3_endpoint_url: str
    s3_access_key: str
    s3_secret_key: str
    s3_bucket: str

    redis_url: str = "redis://127.0.0.1:6379/0"

    qdrant_url: str = "http://127.0.0.1:6333"
    # Named after the model: numbers from two different models cannot be compared.
    qdrant_collection: str = "chunks-bge-small-en-v1.5"
    # Outside the project, so OneDrive and Git leave it alone.
    model_folder: Path = Path.home() / ".cache" / "papermotion-models"

    # Writes the answers. Without a key, everything else still works.
    gemini_api_key: SecretStr | None = None  # SecretStr hides the value if settings are ever printed
    # The journey test puts its own stand-in here. The key is sent to this address, so only change it for tests.
    gemini_url: str = "https://generativelanguage.googleapis.com"
    # The bigger Flash models were often too busy on the free tier. This one answered every time.
    gemini_model: str = "gemini-3.5-flash-lite"
    # Writes Manim code. Better at it, but the free tier allows only 20 requests a day.
    gemini_code_model: str = "gemini-3.6-flash"


settings = Settings()
