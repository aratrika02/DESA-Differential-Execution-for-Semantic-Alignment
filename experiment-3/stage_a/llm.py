"""OpenRouter calls for experiment 3 (cached; records what was actually sent).

Rule: temperature 0 only where the model supports it; a seed only where the
model supports it and one is configured; the token limit is sent in the field
the model supports (max_completion_tokens, else max_tokens). Support comes from
OpenRouter's public model list (GET /api/v1/models, no key needed), saved to
cache/experiment-3/openrouter_models.json on each fetch.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from common import ROOT

MODELS_URL = "https://openrouter.ai/api/v1/models"
MODELS_SNAPSHOT = ROOT / "cache" / "experiment-3" / "openrouter_models.json"
REQUEST_TIMEOUT_SECONDS = 300
_SUPPORTED: dict[str, set[str]] | None = None


def supported_parameters(model: str) -> set[str]:
    global _SUPPORTED
    if _SUPPORTED is None:
        try:
            with urllib.request.urlopen(MODELS_URL, timeout=60) as resp:
                data = json.load(resp)
            MODELS_SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
            MODELS_SNAPSHOT.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            if not MODELS_SNAPSHOT.exists():
                raise
            data = json.loads(MODELS_SNAPSHOT.read_text(encoding="utf-8"))
        _SUPPORTED = {m["id"]: set(m.get("supported_parameters") or []) for m in data["data"]}
    if model not in _SUPPORTED:
        raise RuntimeError(f"{model!r} is not in OpenRouter's model list")
    return _SUPPORTED[model]


def request_params(model: str, reasoning: str | None, max_tokens: int,
                   seed: int | None) -> dict:
    """The parameters sent with the request, given what the model supports."""
    sup = supported_parameters(model)
    params: dict = {}
    if "temperature" in sup:
        params["temperature"] = 0
    if seed is not None and "seed" in sup:
        params["seed"] = seed
    if "max_completion_tokens" in sup:
        params["max_completion_tokens"] = max_tokens
    elif "max_tokens" in sup:
        params["max_tokens"] = max_tokens
    if "response_format" in sup:
        params["response_format"] = {"type": "json_object"}
    if reasoning:
        params["reasoning"] = {"effort": reasoning}
    return params


@dataclass
class Response:
    text: str
    cached: bool
    seconds: float
    params: dict          # what was sent (besides model and messages)
    served_model: str | None
    usage: dict | None


def call(prompt: str, *, system: str, model: str, reasoning: str | None,
         max_tokens: int, cache_dir: Path, prompt_version: str,
         seed: int | None = None, force: bool = False,
         variant: str | None = None) -> Response:
    params = request_params(model, reasoning, max_tokens, seed)
    key = hashlib.sha256(json.dumps(
        [system, prompt, model, params, prompt_version, variant], sort_keys=True
    ).encode("utf-8")).hexdigest()[:20]
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / f"{key}.json"
    if cache_path.exists() and not force:
        c = json.loads(cache_path.read_text(encoding="utf-8"))
        return Response(c["text"], True, 0.0, c["params"], c.get("served_model"), c.get("usage"))

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not set")
    from openai import OpenAI

    client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=api_key,
                    timeout=REQUEST_TIMEOUT_SECONDS, max_retries=1)
    body = {k: v for k, v in params.items() if k == "reasoning"}
    sdk = {k: v for k, v in params.items() if k != "reasoning"}
    started = time.time()
    completion = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        extra_body=body or None,
        **sdk,
    )
    elapsed = round(time.time() - started, 1)
    if not completion.choices:
        raise RuntimeError(f"OpenRouter returned no choices for {model!r}")
    choice = completion.choices[0]
    text = choice.message.content or ""
    finish = getattr(choice, "finish_reason", None) or "unknown"
    usage = completion.usage.model_dump() if getattr(completion, "usage", None) else None
    record = {"text": text, "model": model, "served_model": getattr(completion, "model", None),
              "params": params, "prompt_version": prompt_version, "finish_reason": finish,
              "usage": usage, "seconds": elapsed}
    if finish == "length" or not text.strip():
        failed = cache_dir / "failed"
        failed.mkdir(exist_ok=True)
        record["reasoning_tail"] = str(getattr(choice.message, "reasoning", "") or "")[-20000:]
        (failed / cache_path.name).write_text(json.dumps(record, indent=2), encoding="utf-8")
        raise RuntimeError(f"{model!r}: finish_reason={finish!r}, {len(text)} chars; "
                           f"not cached, saved to {failed / cache_path.name}")
    cache_path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return Response(text, False, elapsed, params, record["served_model"], usage)


@dataclass
class ChatTurn:
    message: dict         # assistant message to append to the conversation
    tool_calls: list      # [{"id", "name", "arguments" (str)}]
    finish_reason: str
    usage: dict | None
    seconds: float
    params: dict


def chat_tools(messages: list[dict], tools: list[dict], *, model: str, reasoning: str | None,
               max_tokens: int, timeout: float, seed: int | None = None) -> ChatTurn:
    """One turn of a tool-calling conversation (no cache; agents log transcripts).
    Sends temperature/seed/token limit only where supported, like call()."""
    params = request_params(model, reasoning, max_tokens, seed)
    params.pop("response_format", None)  # free text + tool calls
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not set")
    from openai import OpenAI

    client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=api_key,
                    timeout=max(5.0, timeout), max_retries=0)
    body = {k: v for k, v in params.items() if k == "reasoning"}
    sdk = {k: v for k, v in params.items() if k != "reasoning"}
    started = time.time()
    completion = client.chat.completions.create(
        model=model, messages=messages, tools=tools, extra_body=body or None, **sdk)
    if not completion.choices:
        raise RuntimeError(f"OpenRouter returned no choices for {model!r}")
    choice = completion.choices[0]
    msg = choice.message
    calls = [{"id": c.id, "name": c.function.name, "arguments": c.function.arguments or "{}"}
             for c in (msg.tool_calls or [])]
    assistant = {"role": "assistant", "content": msg.content or ""}
    if calls:
        assistant["tool_calls"] = [{"id": c["id"], "type": "function",
                                    "function": {"name": c["name"], "arguments": c["arguments"]}}
                                   for c in calls]
    return ChatTurn(assistant, calls, getattr(choice, "finish_reason", None) or "unknown",
                    completion.usage.model_dump() if getattr(completion, "usage", None) else None,
                    round(time.time() - started, 1), params)
