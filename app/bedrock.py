"""Amazon Bedrock wrappers — embeddings (Titan) and chat (Claude).

OFFLINE_MODE (default until AWS Bedrock access is configured) fabricates:
  * deterministic bag-of-words hashing embeddings — texts that share words land
    close in vector space, so semantic recall genuinely works in tests/demo
    without calling AWS;
  * canned/heuristic completions.

Flip OFFLINE_MODE=0 in .env once model access is granted and the SAME code path
uses real Titan + Claude.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from functools import lru_cache

from app.config import settings

_WORD = re.compile(r"[a-záéíóúñü0-9]+", re.IGNORECASE)


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in _WORD.findall(text or "")]


def _fake_embed(text: str, dims: int) -> list[float]:
    """Deterministic hashing embedding. Unigrams + bigrams hashed into `dims`
    buckets with signed accumulation, then L2-normalized. Shared vocabulary ->
    small L2 distance, which is what the C-SPANN index ranks on."""
    vec = [0.0] * dims
    toks = _tokens(text)
    grams = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:], strict=False)]
    for g in grams:
        h = int(hashlib.md5(g.encode()).hexdigest(), 16)
        idx = h % dims
        sign = 1.0 if (h >> 12) & 1 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


@lru_cache(maxsize=1)
def _bedrock_client():
    import boto3  # imported lazily so offline mode needs no AWS at all

    return boto3.client("bedrock-runtime", region_name=settings.aws_region)


def embed(text: str) -> list[float]:
    if settings.offline_mode:
        return _fake_embed(text, settings.embed_dims)
    body = json.dumps(
        {"inputText": text, "dimensions": settings.embed_dims, "normalize": True}
    )
    resp = _bedrock_client().invoke_model(modelId=settings.bedrock_embed_model, body=body)
    return json.loads(resp["body"].read())["embedding"]


def embed_many(texts: list[str]) -> list[list[float]]:
    # Titan embeds one input per call; batch = loop. Offline is cheap anyway.
    return [embed(t) for t in texts]


def complete(system: str, user: str, *, temperature: float = 0.0) -> str:
    """Single-shot text completion via the Bedrock Converse API.

    Offline returns an empty string; callers that need offline behavior (e.g.
    the write policy) implement their own deterministic fallback.
    """
    if settings.offline_mode:
        return ""
    resp = _bedrock_client().converse(
        modelId=settings.bedrock_chat_model,
        system=[{"text": system}],
        messages=[{"role": "user", "content": [{"text": user}]}],
        inferenceConfig={"temperature": temperature, "maxTokens": 1024},
    )
    return resp["output"]["message"]["content"][0]["text"]


def complete_json(system: str, user: str) -> dict | list | None:
    """Completion expected to return JSON. Returns parsed JSON or None."""
    raw = complete(system + "\n\nRespond with ONLY valid JSON, no prose.", user)
    if not raw:
        return None
    raw = raw.strip()
    # tolerate ```json fences
    if raw.startswith("```"):
        raw = raw.split("```", 2)[1].removeprefix("json").strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None
