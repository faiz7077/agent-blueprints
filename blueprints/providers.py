"""OpenAI-compatible inference providers.

Every provider here speaks the OpenAI Chat Completions API, so one client works for all of them:
only the base URL, the API key and the model names change.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from openai import OpenAI


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    key_env: str
    cheap_model: str
    strong_model: str


PROVIDERS: dict[str, Provider] = {
    "groq": Provider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY",
                     "openai/gpt-oss-20b", "openai/gpt-oss-120b"),
    "openrouter": Provider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY",
                           "openai/gpt-oss-20b", "openai/gpt-oss-120b"),
    "huggingface": Provider("huggingface", "https://router.huggingface.co/v1", "HF_TOKEN",
                            "openai/gpt-oss-20b", "openai/gpt-oss-120b"),
}


def load_env(path: str = ".env") -> None:
    """Load KEY=value lines from a .env file without overriding variables already set."""
    if not os.path.exists(path):
        return
    for line in open(path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def make_client(provider: Provider) -> OpenAI:
    key = os.environ.get(provider.key_env)
    if not key:
        raise SystemExit(f"Set {provider.key_env} (in your shell or .env) to use --provider {provider.name}.")
    return OpenAI(base_url=provider.base_url, api_key=key, timeout=60, max_retries=2)
