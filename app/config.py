import os
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # API Keys
    GOOGLE_API_KEY: str = os.getenv("GOOGLE_API_KEY", "")
    
    # Defaults
    DEFAULT_LLM_MODE: str = "online" # "online" (Gemini) or "offline" (LangChain local)
    MAX_AUDITOR_RETRIES: int = 3
    DEFAULT_DPI: int = 300
    
    # Environment file config
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()
