from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from dailycase.llm import (
    DEFAULT_CONFIG_PATH,
    CachedLLM,
    FailoverLLM,
    FakeLLM,
    HttpProvider,
    LLMConfig,
    LLMError,
    LLMResult,
    ProviderConfig,
    build_client,
    load_config,
)

ROOT = Path(__file__).resolve().parent.parent
CFG = ProviderConfig(
    name="alpha", base_url="https://alpha.test/v1", api_key_env="ALPHA_KEY", model="m-1"
)


def ok_body(text: str = "hi", model: str = "m-1") -> dict:
    return {
        "model": model,
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2},
    }


def provider(handler, *, sleeps: list[float] | None = None, max_retries: int = 3) -> HttpProvider:
    sleeps = [] if sleeps is None else sleeps
    return HttpProvider(
        CFG,
        "secret-key",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=sleeps.append,
        max_retries=max_retries,
        backoff_seconds=0.5,
    )


# HttpProvider ----------------------------------------------------------------------------


def test_request_shape_and_response_parsing() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=ok_body("hello"))

    result = provider(handler).complete("be brief", "say hi")

    request = seen[0]
    assert request.url == httpx.URL("https://alpha.test/v1/chat/completions")
    assert request.headers["authorization"] == "Bearer secret-key"
    body = json.loads(request.content)
    assert body["model"] == "m-1"
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert body["messages"][0]["content"] == "be brief"
    assert body["messages"][1]["content"] == "say hi"
    assert (result.text, result.model, result.provider) == ("hello", "m-1", "alpha")
    assert (result.prompt_tokens, result.completion_tokens) == (5, 2)


def test_missing_usage_block_defaults_to_zero_tokens() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "x"}}]})

    result = provider(handler).complete("s", "u")
    assert (result.prompt_tokens, result.completion_tokens) == (0, 0)
    assert result.model == "m-1"


def test_retries_429_then_succeeds_with_a_pause() -> None:
    statuses = iter([429, 200])
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        status = next(statuses)
        return httpx.Response(status, json=ok_body() if status == 200 else {"error": "slow down"})

    assert provider(handler, sleeps=sleeps).complete("s", "u").text == "hi"
    assert len(sleeps) == 1 and sleeps[0] > 0


def test_retries_5xx_and_transport_errors() -> None:
    steps = iter([503, "boom", 200])

    def handler(request: httpx.Request) -> httpx.Response:
        step = next(steps)
        if step == "boom":
            raise httpx.ConnectError("no route", request=request)
        return httpx.Response(step, json=ok_body())

    assert provider(handler).complete("s", "u").text == "hi"


def test_backoff_grows_between_retries() -> None:
    sleeps: list[float] = []
    provider_ = provider(lambda r: httpx.Response(500), sleeps=sleeps, max_retries=4)
    with pytest.raises(LLMError):
        provider_.complete("s", "u")
    assert len(sleeps) == 3
    assert sleeps == sorted(sleeps) and len(set(sleeps)) == 3


def test_gives_up_after_max_retries_and_names_provider_and_status() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503)

    with pytest.raises(LLMError, match=r"alpha.*503"):
        provider(handler, max_retries=3).complete("s", "u")
    assert len(calls) == 3


def test_client_errors_are_not_retried() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(401, json={"error": "bad key"})

    with pytest.raises(LLMError, match="401"):
        provider(handler).complete("s", "u")
    assert len(calls) == 1


def test_malformed_success_body_is_an_error() -> None:
    with pytest.raises(LLMError, match="alpha"):
        provider(lambda r: httpx.Response(200, json={"unexpected": True})).complete("s", "u")


def test_api_key_never_appears_in_error_messages() -> None:
    with pytest.raises(LLMError) as err:
        provider(lambda r: httpx.Response(500)).complete("s", "u")
    assert "secret-key" not in str(err.value)


# FailoverLLM -----------------------------------------------------------------------------


class Stub:
    def __init__(self, name: str, reply: str | Exception) -> None:
        self.name, self.reply, self.calls = name, reply, 0

    def complete(self, system: str, user: str) -> LLMResult:
        self.calls += 1
        if isinstance(self.reply, Exception):
            raise self.reply
        return LLMResult(text=self.reply, model=f"{self.name}-model", provider=self.name)


def test_failover_uses_the_next_provider_when_the_first_fails() -> None:
    first, second = Stub("one", LLMError("down")), Stub("two", "from two")
    result = FailoverLLM([first, second]).complete("s", "u")
    assert (result.text, result.provider) == ("from two", "two")
    assert (first.calls, second.calls) == (1, 1)


def test_failover_stops_at_the_first_success() -> None:
    first, second = Stub("one", "from one"), Stub("two", "from two")
    assert FailoverLLM([first, second]).complete("s", "u").text == "from one"
    assert second.calls == 0


def test_failover_error_names_every_provider_that_failed() -> None:
    llm = FailoverLLM([Stub("one", LLMError("down")), Stub("two", LLMError("quota"))])
    with pytest.raises(LLMError) as err:
        llm.complete("s", "u")
    message = str(err.value)
    assert "one" in message and "two" in message and "down" in message and "quota" in message


def test_failover_with_no_providers_is_an_error() -> None:
    with pytest.raises(LLMError):
        FailoverLLM([]).complete("s", "u")


# CachedLLM -------------------------------------------------------------------------------


def test_cache_hit_skips_the_inner_call_and_persists(tmp_path: Path) -> None:
    inner = Stub("one", "answer")
    cached = CachedLLM(inner, tmp_path)
    assert cached.complete("s", "u").text == "answer"
    assert cached.complete("s", "u").text == "answer"
    assert inner.calls == 1
    assert CachedLLM(Stub("other", "different"), tmp_path).complete("s", "u").text == "answer"


def test_cache_key_covers_both_prompts(tmp_path: Path) -> None:
    inner = Stub("one", "answer")
    cached = CachedLLM(inner, tmp_path)
    cached.complete("s1", "u")
    cached.complete("s2", "u")
    cached.complete("s1", "u2")
    assert inner.calls == 3


def test_failures_are_not_cached(tmp_path: Path) -> None:
    failing = Stub("one", LLMError("down"))
    with pytest.raises(LLMError):
        CachedLLM(failing, tmp_path).complete("s", "u")
    assert CachedLLM(Stub("one", "now fine"), tmp_path).complete("s", "u").text == "now fine"


# FakeLLM ---------------------------------------------------------------------------------


def test_fake_returns_scripted_replies_in_order_and_records_calls() -> None:
    fake = FakeLLM(["a", "b"])
    assert fake.complete("s1", "u1").text == "a"
    assert fake.complete("s2", "u2").text == "b"
    assert fake.calls == [("s1", "u1"), ("s2", "u2")]
    assert FakeLLM(["x"], model="custom").complete("s", "u").model == "custom"


def test_fake_raises_scripted_exceptions_and_runs_out_loudly() -> None:
    fake = FakeLLM([LLMError("boom"), "fine"])
    with pytest.raises(LLMError, match="boom"):
        fake.complete("s", "u")
    assert fake.complete("s", "u").text == "fine"
    with pytest.raises(AssertionError, match="no scripted reply"):
        fake.complete("s", "u")


def test_fake_handler_computes_replies() -> None:
    fake = FakeLLM(handler=lambda system, user: f"{system}|{user}")
    assert fake.complete("S", "U").text == "S|U"


# Config and client building --------------------------------------------------------------


def test_repo_config_loads_and_holds_no_secrets_or_model_ids() -> None:
    config = load_config(DEFAULT_CONFIG_PATH)
    assert config.providers
    for p in config.providers:
        assert p.base_url.startswith("https://")
        assert p.api_key_env.isupper() and p.api_key_env.endswith("_KEY")
        assert p.model == "", f"{p.name}: fill model ids locally after checking provider docs"


def test_every_env_var_in_the_config_is_listed_in_env_example() -> None:
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    for p in load_config(DEFAULT_CONFIG_PATH).providers:
        assert f"{p.api_key_env}=" in example


def test_env_example_has_no_values() -> None:
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            assert line.endswith("="), f"{line.split('=')[0]} has a value in .env.example"


def two_provider_config() -> LLMConfig:
    return LLMConfig(
        providers=[
            ProviderConfig(name="a", base_url="https://a.test/v1", api_key_env="A_KEY", model="ma"),
            ProviderConfig(name="b", base_url="https://b.test/v1", api_key_env="B_KEY", model="mb"),
        ],
        max_retries=2,
        backoff_seconds=0.1,
    )


def test_build_client_skips_providers_without_a_key() -> None:
    client = build_client(two_provider_config(), {"B_KEY": "kb"})
    assert isinstance(client, FailoverLLM)
    assert [p.name for p in client.providers] == ["b"]  # type: ignore[attr-defined]


def test_build_client_skips_providers_without_a_model_id() -> None:
    config = two_provider_config()
    config.providers[0] = config.providers[0].model_copy(update={"model": ""})
    client = build_client(config, {"A_KEY": "ka", "B_KEY": "kb"})
    assert [p.name for p in client.providers] == ["b"]  # type: ignore[attr-defined]


def test_build_client_keeps_config_order() -> None:
    client = build_client(two_provider_config(), {"A_KEY": "ka", "B_KEY": "kb"})
    assert [p.name for p in client.providers] == ["a", "b"]  # type: ignore[attr-defined]


def test_build_client_with_nothing_usable_explains_what_is_missing() -> None:
    with pytest.raises(LLMError) as err:
        build_client(two_provider_config(), {"UNRELATED": "super-secret"})
    message = str(err.value)
    assert "no usable" in message.lower()
    assert "A_KEY" in message and "B_KEY" in message
    assert "super-secret" not in message


def test_build_client_wraps_in_a_cache_when_given_a_directory(tmp_path: Path) -> None:
    client = build_client(two_provider_config(), {"A_KEY": "ka"}, cache_dir=tmp_path)
    assert isinstance(client, CachedLLM)
