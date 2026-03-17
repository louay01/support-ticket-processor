from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Google Gemini
    google_api_key: str
    google_model: str = "gemini-2.0-flash"
    google_max_tokens: int = 2048
    google_temperature: float = 0.1

    # LLM retry
    llm_max_retries: int = 3
    llm_retry_delay_seconds: float = 1.5

    # Deduplication
    dedup_model: str = "all-MiniLM-L6-v2"
    dedup_similarity_threshold: float = 0.88
    dedup_backend: Literal["sqlite", "memory"] = "sqlite"
    dedup_db_path: str = "data/dedup_store.db"
    dedup_max_store_size: int = 10_000

    # Review queue
    review_queue_path: str = "data/review_queue.jsonl"
    confidence_threshold: float = 0.70

    # Routing
    routing_config_path: str = "config/routing.yaml"

    # Batch
    batch_max_workers: int = 4

    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_title: str = "Support Ticket Processor"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
