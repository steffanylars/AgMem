"""Central configuration, loaded from environment (.env in dev)."""

from __future__ import annotations

import os
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


def _bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    """Runtime settings. Import the singleton `settings`."""

    def __init__(self) -> None:
        self.cockroach_url: str = os.getenv(
            "COCKROACH_URL",
            "postgresql://root@localhost:26257/defaultdb?sslmode=disable",
        )
        self.aws_region: str = os.getenv("AWS_REGION", "us-east-1")
        self.bedrock_chat_model: str = os.getenv(
            "BEDROCK_CHAT_MODEL", "us.anthropic.claude-haiku-4-5-20251001-v1:0"
        )
        self.bedrock_embed_model: str = os.getenv(
            "BEDROCK_EMBED_MODEL", "amazon.titan-embed-text-v2:0"
        )
        self.embed_dims: int = int(os.getenv("EMBED_DIMS", "1024"))
        self.ccloud_api_key: str = os.getenv("CCLOUD_API_KEY", "")
        # OFFLINE_MODE fabricates deterministic embeddings + canned LLM replies
        # so the full stack runs and tests pass without AWS Bedrock access.
        self.offline_mode: bool = _bool("OFFLINE_MODE", True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
