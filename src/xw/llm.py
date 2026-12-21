"""Local-LLM client: LM Studio (or any OpenAI-compatible server: llama.cpp, vLLM) or Ollama's native API.

Both backends use schema-constrained output so the model can only emit JSON that matches the schema.
[Unverified] Behaviour details (the `think` flag, json_schema support) vary by server version; run
`xw doctor --smoke` against your server to confirm.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx

from .config import Config


class LLMError(Exception):
    pass


PROVIDERS = ("lmstudio", "openai", "ollama")


def base_url(provider: str, endpoint: str) -> str:
    """LM Studio and other OpenAI-compatible servers serve their API under /v1; add it when the endpoint
    is given as a bare host:port (as in `http://127.0.0.1:42117`). Ollama's native API has no prefix."""
    url = endpoint.rstrip("/")
    if provider != "ollama" and not url.endswith("/v1"):
        url += "/v1"
    return url


_THINK = re.compile(r"<think>.*?</think>", re.S)


def parse_json_loose(text: str) -> dict[str, Any]:
    """Parse a JSON object from model output, tolerating think-tags and stray prose or code fences."""
    text = _THINK.sub("", text).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise LLMError(f"no JSON object in model output: {text[:200]!r}") from None
        try:
            value = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LLMError(f"invalid JSON from model: {exc}") from exc
    if not isinstance(value, dict):
        raise LLMError("model returned JSON that is not an object")
    return value


class LLM:
    def __init__(self, cfg: Config, client: httpx.Client | None = None, model: str | None = None):
        self.c = cfg.llm
        self.model = model or self.c.model
        self.client = client or httpx.Client(timeout=self.c.timeout_s)
        self.provider = str(self.c.provider).lower()
        if self.provider not in PROVIDERS:
            raise LLMError(f"unknown llm.provider {self.c.provider!r}; use one of {PROVIDERS}")
        self.effort = str(self.c.reasoning_effort or "").lower()
        self.base = base_url(self.provider, str(self.c.endpoint))
        key = os.environ.get(str(self.c.api_key_env or ""), "") if self.c.api_key_env else ""
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}

    # -- discovery --------------------------------------------------------------------------
    def list_models(self) -> list[str]:
        if self.provider == "ollama":
            r = self.client.get(f"{self.base}/api/tags", headers=self.headers)
            r.raise_for_status()
            return [m["name"] for m in r.json().get("models", [])]
        r = self.client.get(f"{self.base}/models", headers=self.headers)
        r.raise_for_status()
        return [m["id"] for m in r.json().get("data", [])]

    # -- chat -------------------------------------------------------------------------------
    def _raw_chat(self, system: str, user: str, schema: dict[str, Any] | None) -> str:
        if self.provider == "ollama":
            body: dict[str, Any] = {
                "model": self.model,
                "stream": False,
                "keep_alive": "30m",
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "options": {"temperature": self.c.temperature, "num_ctx": self.c.num_ctx, "num_predict": self.c.max_output_tokens},
            }
            if schema is not None:
                body["format"] = schema
            if self.effort == "none":
                body["think"] = False
            elif self.effort in ("low", "medium", "high"):
                body["think"] = self.effort  # [Unverified] only some models accept level strings
            r = self.client.post(f"{self.base}/api/chat", json=body, headers=self.headers)
            if r.status_code == 400 and isinstance(body.get("think"), str):  # model without effort levels
                del body["think"]
                r = self.client.post(f"{self.base}/api/chat", json=body, headers=self.headers)
            r.raise_for_status()
            data = r.json()
            if data.get("model") != self.model or data.get("done") is not True or data.get("done_reason", "stop") != "stop":
                raise LLMError("Wrong model or incomplete Ollama response")
            return data["message"]["content"]

        body = {
            "model": self.model,
            "temperature": self.c.temperature,
            "max_tokens": self.c.max_output_tokens,   # a looping generation otherwise runs until the timeout
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if self.effort:
            body["reasoning_effort"] = self.effort
        if schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "extraction", "schema": schema}}
        url = f"{self.base}/chat/completions"
        r = self.client.post(url, json=body, headers=self.headers)
        # Degrade step by step when a server rejects an optional field (HTTP 400).
        if r.status_code == 400 and "reasoning_effort" in body and self.effort != "none":
            del body["reasoning_effort"]
            r = self.client.post(url, json=body, headers=self.headers)
        if r.status_code == 400 and schema is not None:  # server without json_schema support
            body["response_format"] = {"type": "json_object"}
            r = self.client.post(url, json=body, headers=self.headers)
        r.raise_for_status()
        data = r.json()
        served = data.get("model")
        if served != self.model:
            # The router can swap models under us (another client loads a different one). A verdict from the wrong
            # model must never be stored as if the configured verifier had made it.
            raise LLMError(f"server answered with model {served!r}, not the requested {self.model!r}")
        choices = data["choices"]
        if not isinstance(choices, list) or len(choices) != 1 or choices[0].get("finish_reason") != "stop":
            raise LLMError("Incomplete model response")
        return choices[0]["message"]["content"]

    def chat_json(self, system: str, user: str, schema: dict[str, Any] | None = None) -> dict[str, Any]:
        """Return a parsed JSON object; retry with a repair note when the output is not valid JSON."""
        last: Exception | None = None
        prompt = user
        for _ in range(self.c.max_retries + 1):
            try:
                return parse_json_loose(self._raw_chat(system, prompt, schema))
            except LLMError as exc:
                last = exc
                prompt = user + "\n\nYour previous reply was not valid JSON. Reply with ONLY one JSON object that matches the schema."
            except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
                raise LLMError("Malformed server response") from exc
            except httpx.HTTPError as exc:
                raise LLMError(f"LLM server error: {type(exc).__name__}: {exc}") from exc
        raise LLMError(str(last))
