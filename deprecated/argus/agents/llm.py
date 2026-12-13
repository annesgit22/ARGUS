"""DeepSeek V4 Flash client.

DeepSeek exposes an OpenAI-compatible Chat Completions API, so the official
``openai`` SDK is pointed at ``https://api.deepseek.com``. Keeping the client
behind this thin wrapper means the rest of ARGUS never imports the SDK, and a
test can substitute a stub by implementing :meth:`LLMClient.complete`.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..config import LLMSettings, get_settings

log = logging.getLogger("argus.llm")


class LLMUnavailableError(RuntimeError):
    """Raised when no API key is configured or the provider cannot be reached."""


@dataclass
class LLMResponse:
    text: str
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_seconds: float = 0.0
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "latency_seconds": round(self.latency_seconds, 3),
        }


class LLMClient(Protocol):
    """The only interface the rest of ARGUS depends on."""

    def complete(
        self, system: str, user: str, *, json_mode: bool = False
    ) -> LLMResponse: ...

    @property
    def available(self) -> bool: ...


class DeepSeekClient:
    """Chat completions against DeepSeek V4 Flash."""

    def __init__(self, settings: LLMSettings | None = None) -> None:
        self.settings = settings or get_settings().llm
        self._client: Any | None = None

    @property
    def available(self) -> bool:
        return self.settings.configured

    @property
    def model(self) -> str:
        return self.settings.model

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.settings.configured:
            raise LLMUnavailableError(
                "DEEPSEEK_API_KEY is not set. Add it to your .env file to enable "
                "SQL generation. Exploration, the schema graph, memory, and drift "
                "detection all work without it."
            )
        try:
            from openai import OpenAI
        except ImportError as err:  # pragma: no cover - dependency is declared
            raise LLMUnavailableError(
                "The 'openai' package is required to talk to DeepSeek. "
                "Install it with: pip install openai"
            ) from err

        self._client = OpenAI(
            api_key=self.settings.api_key,
            base_url=self.settings.base_url,
            timeout=self.settings.timeout,
            max_retries=self.settings.max_retries,
        )
        return self._client

    def complete(self, system: str, user: str, *, json_mode: bool = False) -> LLMResponse:
        client = self._ensure_client()
        started = time.monotonic()

        kwargs: dict[str, Any] = {
            "model": self.settings.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.settings.temperature,
            "max_tokens": self.settings.max_tokens,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        try:
            completion = client.chat.completions.create(**kwargs)
        except Exception as err:
            raise LLMUnavailableError(f"DeepSeek request failed: {err}") from err

        latency = time.monotonic() - started
        choice = completion.choices[0] if completion.choices else None
        text = (choice.message.content or "") if choice else ""
        usage = getattr(completion, "usage", None)

        return LLMResponse(
            text=text,
            model=getattr(completion, "model", self.settings.model),
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
            latency_seconds=latency,
        )


class NullClient:
    """Stand-in used when no API key is configured.

    It keeps the pipeline importable and the deterministic half fully usable;
    only the SQL-generation node raises.
    """

    available = False
    model = "unconfigured"

    def complete(self, system: str, user: str, *, json_mode: bool = False) -> LLMResponse:
        raise LLMUnavailableError(
            "No LLM is configured. Set DEEPSEEK_API_KEY to enable SQL generation."
        )


def build_client(settings: LLMSettings | None = None) -> LLMClient:
    settings = settings or get_settings().llm
    if settings.configured:
        return DeepSeekClient(settings)
    log.warning("No DEEPSEEK_API_KEY found; SQL generation is disabled.")
    return NullClient()


# ------------------------------------------------------------------ parsing

_FENCE = re.compile(r"```(?:sql|json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def extract_code_block(text: str) -> str:
    """Pull SQL out of a fenced block, or return the text unchanged."""
    match = _FENCE.search(text or "")
    if match:
        return match.group(1).strip()
    return (text or "").strip()


def extract_json(text: str) -> dict[str, Any]:
    """Parse a JSON object from a model response, tolerating fences and prose."""
    candidate = extract_code_block(text)
    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, dict):
            return parsed
    except (TypeError, ValueError):
        pass

    # Fall back to the outermost balanced object in the raw text.
    raw = text or ""
    start = raw.find("{")
    if start == -1:
        return {}
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(raw)):
        char = raw[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                try:
                    parsed = json.loads(raw[start : index + 1])
                    return parsed if isinstance(parsed, dict) else {}
                except (TypeError, ValueError):
                    return {}
    return {}
