"""One place that decides which LLM provider the app talks to.

* Azure OpenAI - used when AZURE_OPENAI_ENDPOINT is set. Uses the Azure OpenAI v1 API
  (``<endpoint>/openai/v1/``), so the standard ``openai`` client works unchanged and
  ``model=`` is the *deployment name*.
    AZURE_OPENAI_ENDPOINT          https://<resource>.openai.azure.com
    AZURE_OPENAI_API_KEY           key (on App Service this comes from Key Vault)
    AZURE_OPENAI_CHAT_DEPLOYMENTS  comma-separated chat deployment names; first is the default
    AZURE_OPENAI_EMBED_DEPLOYMENT  embedding deployment (text-embedding-3-small)
* OpenAI - otherwise, using OPENAI_API_KEY and OPENAI_MODEL.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

OPENAI_CHAT_MODELS = ["gpt-5.5", "gpt-5.4-mini", "gpt-4.1", "gpt-4.1-mini"]


def is_azure() -> bool:
    return bool(os.getenv("AZURE_OPENAI_ENDPOINT"))


def provider() -> str:
    return "Azure OpenAI" if is_azure() else "OpenAI"


@lru_cache(maxsize=1)
def get_client() -> OpenAI:
    if is_azure():
        key = os.getenv("AZURE_OPENAI_API_KEY")
        if not key:
            raise RuntimeError("AZURE_OPENAI_API_KEY not set")
        endpoint = os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/")
        return OpenAI(base_url=f"{endpoint}/openai/v1/", api_key=key)
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY not set - add it to .env")
    return OpenAI()


def chat_models() -> list[str]:
    """Chat models (Azure: deployment names) offered in the UI; the first is the default."""
    if is_azure():
        names = [n.strip() for n in os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENTS", "").split(",") if n.strip()]
        if not names:
            raise RuntimeError("AZURE_OPENAI_CHAT_DEPLOYMENTS not set")
        return names
    default = os.getenv("OPENAI_MODEL", OPENAI_CHAT_MODELS[0])
    return [default] + [m for m in OPENAI_CHAT_MODELS if m != default]


def default_chat_model() -> str:
    return chat_models()[0]


def embed_model() -> str:
    if is_azure():
        return os.getenv("AZURE_OPENAI_EMBED_DEPLOYMENT", "text-embedding-3-small")
    return "text-embedding-3-small"
