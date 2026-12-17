"""Azure OpenAI wrapper with cost and reliability controls.

* Managed identity (DefaultAzureCredential) or AOAI_API_KEY for local tests.
* Per-request token limit, daily token budget per agent, low temperature.
* Retries with backoff on 429 and timeouts; sh.llm.* metrics and llm.call spans
  (token counts only - never prompt or response text).
* When no endpoint is configured, or the budget is spent, or the model keeps
  failing, available() is False and agents use their deterministic rule-based
  flow (the runbook fallback for LLM throttling)."""
from __future__ import annotations

import threading
import time
from datetime import date

from langchain_core.exceptions import OutputParserException
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import ChatPromptTemplate
from opentelemetry.trace import SpanKind

from common.config import env, env_int
from common.logging import log_event
from common.telemetry import inc, span

_USAGE: dict = {}
_LOCK = threading.Lock()
_CLIENT: dict = {}
# LangChain building blocks (section 5.2): one prompt template for every agent and a structured-output parser.
# Values are passed as variables, so text inside them is never re-templated (prompt-injection safe).
_PROMPT = ChatPromptTemplate.from_messages([("system", "{system}"), ("user", "{user}")])
_JSON = JsonOutputParser()
_ROLE = {"system": "system", "human": "user"}


def build_messages(system: str, user: str) -> list[dict]:
    return [{"role": _ROLE[m.type], "content": m.content} for m in _PROMPT.format_messages(system=system, user=user)]


def _client():
    if "c" in _CLIENT:
        return _CLIENT["c"]
    from openai import AzureOpenAI

    endpoint, api_version = env("AOAI_ENDPOINT"), env("AOAI_API_VERSION", "2025-04-01-preview")
    if env("AOAI_API_KEY"):
        c = AzureOpenAI(azure_endpoint=endpoint, api_key=env("AOAI_API_KEY"), api_version=api_version, timeout=20)
    else:
        from azure.identity import DefaultAzureCredential, get_bearer_token_provider

        provider = get_bearer_token_provider(DefaultAzureCredential(managed_identity_client_id=env("AZURE_CLIENT_ID")),
                                             "https://cognitiveservices.azure.com/.default")
        c = AzureOpenAI(azure_endpoint=endpoint, azure_ad_token_provider=provider, api_version=api_version,
                        timeout=20)
    _CLIENT["c"] = c
    return c


def _spent(agent: str) -> int:
    with _LOCK:
        day, used = _USAGE.get(agent, (date.today(), 0))
        if day != date.today():
            _USAGE[agent] = (date.today(), 0)
            return 0
        return used


def _charge(agent: str, tokens: int) -> None:
    with _LOCK:
        day, used = _USAGE.get(agent, (date.today(), 0))
        _USAGE[agent] = (date.today(), (used if day == date.today() else 0) + tokens)


_BREAKER = {"open_until": 0.0}  # model unreachable -> use the Python rules for a while (fail fast)


def available(agent: str) -> bool:
    if not (env("AOAI_ENDPOINT") and env("CHAT_DEPLOYMENT")) or env("LLM_MODE", "auto") == "offline":
        return False
    if time.monotonic() < _BREAKER["open_until"]:
        return False
    if _spent(agent) >= env_int("DAILY_TOKEN_BUDGET", 200_000):
        log_event("llm.budget_exhausted", level="WARNING", agent=agent, error_code="LLM_RATE_LIMIT")
        return False
    return True


def _reasoning_model(deployment: str) -> bool:
    """GPT-5 and o-series deployments reject temperature/max_tokens. AOAI_REASONING_MODEL=true|false overrides."""
    flag = env("AOAI_REASONING_MODEL", "auto").lower()
    if flag in ("true", "false"):
        return flag == "true"
    d = (deployment or "").lower()
    return d.startswith(("o1", "o3", "o4")) or "gpt-5" in d or "gpt5" in d


def complete(agent: str, system: str, user: str, json_mode: bool = False, max_tokens: int | None = None) -> str | None:
    """Return the model text, or None so the caller can use its rule-based path."""
    if not available(agent):
        return None
    deployment = env("CHAT_DEPLOYMENT")
    limit = min(max_tokens or 600, env_int("MAX_TOKENS_PER_REQUEST", 800))
    for attempt in range(3):
        with span("llm.call", kind=SpanKind.CLIENT, deployment=deployment, agent=agent, attempt=attempt) as s:
            try:
                kwargs = {"model": deployment, "messages": build_messages(system, user)}
                if _reasoning_model(deployment):
                    # GPT-5 / o-series: no temperature, completion budget includes reasoning tokens
                    kwargs.update(max_completion_tokens=limit, reasoning_effort=env("REASONING_EFFORT", "minimal"))
                else:
                    kwargs.update(temperature=0.1, max_tokens=limit)
                if json_mode:
                    kwargs["response_format"] = {"type": "json_object"}
                resp = _client().chat.completions.create(**kwargs)
                usage = resp.usage
                s.set_attribute("tokens_in", usage.prompt_tokens)
                s.set_attribute("tokens_out", usage.completion_tokens)
                inc("sh.llm.tokens", usage.prompt_tokens, deployment=deployment, kind="prompt", agent=agent)
                inc("sh.llm.tokens", usage.completion_tokens, deployment=deployment, kind="completion", agent=agent)
                _charge(agent, usage.total_tokens)
                return resp.choices[0].message.content
            except Exception as exc:  # classify, retry the transient ones
                code = _classify(exc)
                inc("sh.llm.errors", code=code)
                log_event("llm.error", level="WARNING", agent=agent, error_code=f"LLM_{code.upper()}", attempt=attempt)
                if code not in ("429", "timeout"):
                    if code in ("deployment", "error"):  # wrong name, deleted resource, auth, DNS
                        _BREAKER["open_until"] = time.monotonic() + env_int("LLM_BREAKER_SECONDS", 60)
                        log_event("llm.breaker_open", level="WARNING", agent=agent, error_code="DEP_UNAVAILABLE")
                    return None
                time.sleep(min(2 ** attempt, 8))
    return None


def complete_json(agent: str, system: str, user: str, max_tokens: int | None = None) -> dict | None:
    text = complete(agent, system, user, json_mode=True, max_tokens=max_tokens)
    if not text:
        return None
    try:
        data = _JSON.parse(text)  # tolerates ```json fences
        return data if isinstance(data, dict) else None
    except (OutputParserException, ValueError):
        inc("sh.llm.errors", code="parse")
        return None


def _classify(exc: Exception) -> str:
    name = type(exc).__name__.lower()
    status = getattr(exc, "status_code", None)
    if status == 429 or "ratelimit" in name:
        return "429"
    if "timeout" in name:
        return "timeout"
    if status == 400 and "content_filter" in str(getattr(exc, "body", "")):
        return "filter"
    if status == 404 or "notfound" in name:
        return "deployment"
    return "error"
