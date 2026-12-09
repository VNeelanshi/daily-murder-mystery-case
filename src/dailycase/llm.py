from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "data" / "llm.json"
DEFAULT_CACHE_DIR = Path(__file__).resolve().parents[2] / ".cache" / "llm"


class LLMError(RuntimeError):
    pass


class LLMResult(BaseModel):
    text: str
    model: str
    provider: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class LLMClient(Protocol):
    def complete(self, system: str, user: str) -> LLMResult: ...


class ProviderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    base_url: str
    api_key_env: str
    model: str = ""


class LLMConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    providers: list[ProviderConfig]
    max_retries: int = 3
    backoff_seconds: float = 1.0
    timeout_seconds: float = 30.0


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> LLMConfig:
    raise NotImplementedError


class HttpProvider:
    """One OpenAI-compatible chat endpoint. Retries 429, 5xx and transport errors with backoff."""

    def __init__(
        self,
        config: ProviderConfig,
        api_key: str,
        *,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_retries: int = 3,
        backoff_seconds: float = 1.0,
    ) -> None:
        raise NotImplementedError

    @property
    def name(self) -> str:
        raise NotImplementedError

    def complete(self, system: str, user: str) -> LLMResult:
        raise NotImplementedError


class FailoverLLM:
    """Tries providers in order; the first success wins."""

    def __init__(self, providers: Sequence[LLMClient]) -> None:
        raise NotImplementedError

    providers: list[LLMClient]

    def complete(self, system: str, user: str) -> LLMResult:
        raise NotImplementedError


class CachedLLM:
    """On-disk response cache for development; keyed on the exact prompts."""

    def __init__(self, inner: LLMClient, cache_dir: Path) -> None:
        raise NotImplementedError

    def complete(self, system: str, user: str) -> LLMResult:
        raise NotImplementedError


class FakeLLM:
    """Scripted client for tests. `responses` items are returned in order (an Exception item is
    raised instead), or pass a `handler(system, user) -> str` to compute replies."""

    def __init__(
        self,
        responses: Sequence[str | Exception] | None = None,
        *,
        handler: Callable[[str, str], str] | None = None,
        model: str = "fake-model",
    ) -> None:
        raise NotImplementedError

    calls: list[tuple[str, str]]

    def complete(self, system: str, user: str) -> LLMResult:
        raise NotImplementedError


def build_client(
    config: LLMConfig,
    env: Mapping[str, str],
    *,
    sleep: Callable[[float], None] = time.sleep,
    client: httpx.Client | None = None,
    cache_dir: Path | None = None,
) -> LLMClient:
    """Failover over providers that have both a model id and a key in `env`."""
    raise NotImplementedError
