from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, ConfigDict

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "data" / "llm.json"
DEFAULT_CACHE_DIR = Path(__file__).resolve().parents[2] / ".cache" / "llm"
TEMPERATURE = 0.7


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
    return LLMConfig.model_validate_json(path.read_text(encoding="utf-8"))


def extract_json(text: str) -> Any:
    """Parse a model reply as JSON, tolerating a markdown code fence. Raises ValueError."""
    candidate = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", candidate, re.DOTALL)
    if fenced:
        candidate = fenced.group(1).strip()
    return json.loads(candidate)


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
        timeout_seconds: float = 30.0,
    ) -> None:
        self._config = config
        self._api_key = api_key
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self._sleep = sleep
        self._max_retries = max(1, max_retries)
        self._backoff = backoff_seconds

    @property
    def name(self) -> str:
        return self._config.name

    def complete(self, system: str, user: str) -> LLMResult:
        url = self._config.base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": self._config.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": TEMPERATURE,
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        last = "no attempt was made"
        for attempt in range(self._max_retries):
            if attempt:
                self._sleep(self._backoff * 2 ** (attempt - 1))
            try:
                response = self._client.post(url, json=payload, headers=headers)
            except httpx.TransportError as exc:
                last = f"transport error ({type(exc).__name__})"
                continue
            status = response.status_code
            if status == 429 or status >= 500:
                last = f"HTTP {status}"
                continue
            if status >= 400:
                raise LLMError(f"{self.name}: HTTP {status}, not retried")
            return self._parse(response)
        raise LLMError(f"{self.name}: gave up after {self._max_retries} attempts (last: {last})")

    def _parse(self, response: httpx.Response) -> LLMResult:
        try:
            body = response.json()
            text = body["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise TypeError("content is not text")
            usage = body.get("usage") or {}
            return LLMResult(
                text=text,
                model=body.get("model") or self._config.model,
                provider=self.name,
                prompt_tokens=int(usage.get("prompt_tokens", 0)),
                completion_tokens=int(usage.get("completion_tokens", 0)),
            )
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"{self.name}: unexpected response shape ({exc})") from exc


def _name_of(client: object) -> str:
    return str(getattr(client, "name", type(client).__name__))


class FailoverLLM:
    """Tries providers in order; the first success wins."""

    def __init__(self, providers: Sequence[LLMClient]) -> None:
        self.providers = list(providers)

    def complete(self, system: str, user: str) -> LLMResult:
        if not self.providers:
            raise LLMError("no providers configured")
        failures: list[str] = []
        for provider in self.providers:
            try:
                return provider.complete(system, user)
            except LLMError as exc:
                failures.append(f"{_name_of(provider)}: {exc}")
        raise LLMError("all providers failed: " + "; ".join(failures))


class CachedLLM:
    """On-disk response cache for development; keyed on the exact prompts."""

    def __init__(self, inner: LLMClient, cache_dir: Path) -> None:
        self._inner = inner
        self._dir = cache_dir

    def complete(self, system: str, user: str) -> LLMResult:
        key = hashlib.sha256(json.dumps([system, user]).encode("utf-8")).hexdigest()
        path = self._dir / f"{key}.json"
        if path.is_file():
            return LLMResult.model_validate_json(path.read_text(encoding="utf-8"))
        result = self._inner.complete(system, user)
        self._dir.mkdir(parents=True, exist_ok=True)
        path.write_text(result.model_dump_json(), encoding="utf-8")
        return result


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
        self._responses = list(responses or [])
        self._handler = handler
        self.model = model
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> LLMResult:
        self.calls.append((system, user))
        if self._handler is not None:
            text = self._handler(system, user)
        else:
            if not self._responses:
                raise AssertionError(f"FakeLLM: no scripted reply left for call {len(self.calls)}")
            item = self._responses.pop(0)
            if isinstance(item, Exception):
                raise item
            text = item
        return LLMResult(text=text, model=self.model, provider="fake")


class MeteredLLM:
    """Passes calls through and totals the tokens reported by the provider."""

    def __init__(self, inner: LLMClient) -> None:
        self._inner = inner
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.calls = 0

    def complete(self, system: str, user: str) -> LLMResult:
        result = self._inner.complete(system, user)  # a failed call raises before any counting
        self.prompt_tokens += result.prompt_tokens
        self.completion_tokens += result.completion_tokens
        self.calls += 1
        return result


def build_client(
    config: LLMConfig,
    env: Mapping[str, str],
    *,
    sleep: Callable[[float], None] = time.sleep,
    client: httpx.Client | None = None,
    cache_dir: Path | None = None,
) -> LLMClient:
    """Failover over providers that have both a model id and a key in `env`."""
    usable: list[LLMClient] = []
    skipped: list[str] = []
    for provider in config.providers:
        if not provider.model:
            skipped.append(f"{provider.name} (no model id in the config file)")
        elif not env.get(provider.api_key_env):
            skipped.append(f"{provider.name} (set {provider.api_key_env})")
        else:
            usable.append(
                HttpProvider(
                    provider,
                    env[provider.api_key_env],
                    client=client,
                    sleep=sleep,
                    max_retries=config.max_retries,
                    backoff_seconds=config.backoff_seconds,
                    timeout_seconds=config.timeout_seconds,
                )
            )
    if not usable:
        raise LLMError("no usable LLM providers: " + ", ".join(skipped))
    failover = FailoverLLM(usable)
    return CachedLLM(failover, cache_dir) if cache_dir is not None else failover
