import os
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # API Keys
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    CEREBRAS_API_KEY: str = os.getenv("CEREBRAS_API_KEY", "")
    
    # Defaults
    DEFAULT_LLM_MODE: str = "online" 
    
    # Role: Architect (Parsing & Layout)
    ARCHITECT_PROVIDER: str = "groq"
    ARCHITECT_MODEL: str = "llama-3.3-70b-versatile"

    # Role: Synthesizer (Data Generation)
    SYNTHESIZER_PROVIDER: str = "cerebras"
    SYNTHESIZER_MODEL: str = "llama3.1-8b"

    # Role: Vision Extraction
    VISION_PROVIDER: str = "groq"
    VISION_MODEL: str = "meta-llama/llama-4-scout-17b-16e-instruct"

    MAX_AUDITOR_RETRIES: int = 3
    DEFAULT_DPI: int = 300
    
    # Storage
    OUTPUT_DIR: str = os.getenv("OUTPUT_DIR", "outputs/pdfs")
    MANIFEST_DIR: str = os.getenv("MANIFEST_DIR", "outputs/manifests")
    
    # Environment file config
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()
