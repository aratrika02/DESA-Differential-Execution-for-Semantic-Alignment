"""OpenRouter chat calls (cached; records what was actually sent).

Follows the SDSL convention (experiment-3/stage_a/llm.py):
- temperature, seed, token-limit field and JSON mode are sent only where the model supports them,
  according to OpenRouter's public model list (GET /api/v1/models, no key needed); a snapshot is saved;
- every answer is cached on disk, keyed by messages + model + sent parameters + prompt hash;
- an empty or cut-off answer is not cached; it is saved under failed/ and raised.
Additions: optional provider pinning, the provider that served each call (and whether it differs
from the pinned one), usage/cost recording (OpenRouter usage accounting),
retries with exponential back-off on rate limits / server errors / timeouts (not on bad requests),
thread-safe totals (the scorer calls in parallel).
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

MODELS_URL = "https://openrouter.ai/api/v1/models"
BASE_URL = "https://openrouter.ai/api/v1"


class LLMError(RuntimeError):
    pass


def _retryable(e: Exception) -> bool:
    """Rate limits (429), server errors (5xx), timeouts and connection errors are retried;
    other errors (bad request, auth, unknown model) are not."""
    status = getattr(e, "status_code", None)
    if status is not None:
        return status == 429 or status >= 500
    name = type(e).__name__
    return name in ("APIConnectionError", "APITimeoutError", "Timeout", "ConnectionError")


@dataclass
class Response:
    text: str
    cached: bool
    seconds: float
    params: dict
    served_model: Optional[str]
    usage: Optional[dict]
    finish_reason: str
    cache_key: str
    served_provider: Optional[str] = None


@dataclass
class ToolTurn:
    message: dict          # assistant message to append to the conversation
    tool_calls: list       # [{"id", "name", "arguments" (JSON string)}]
    finish_reason: str
    usage: Optional[dict]
    seconds: float
    params: dict
    cached: bool
    served_provider: Optional[str]
    cache_key: str
    reasoning_chars: int = 0


@dataclass
class RoleConfig:
    model: str
    reasoning: Optional[str] = None      # sent as {"effort": value}: "none" (off), "low", "high", ...; None = not sent
    max_tokens: int = 16000
    temperature: Optional[float] = 0.0   # None = not sent
    seed: Optional[int] = None
    provider: Optional[dict] = None      # OpenRouter provider routing, e.g. {"order": [...], "allow_fallbacks": false}
    timeout_seconds: float = 300.0
    loop_guard: bool = False             # chat(): stream the answer and stop when the reasoning repeats itself
                                         # (not a request parameter: cache keys are unchanged)


def reasoning_loops(text: str, window: int = 200, repeats: int = 3, span: int = 20000) -> bool:
    """True when the last `window` characters of the reasoning occur `repeats` times in its last `span`
    characters: the model is writing the same passage again and again (2026-12-12: 23 of 42 saved failed
    Qwen calls did this until the token limit)."""
    tail = text[-span:]
    probe = tail[-window:]
    if len(tail) < window * repeats or len(probe.strip()) < window // 2:
        return False
    return tail.count(probe) >= repeats


@dataclass
class Totals:
    calls: int = 0
    cached_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float = 0.0
    failures: int = 0
    retries: int = 0                              # API calls retried after 429 / 5xx / network errors
    seconds_waiting: float = 0.0                  # total back-off time
    provider_mismatches: int = 0                  # served by a provider other than the pinned one
    loops_aborted: int = 0                        # streamed calls stopped because the reasoning repeated itself
    loop_seconds: float = 0.0                     # time spent in those calls before stopping
    served_providers: Dict[str, int] = field(default_factory=dict)
    by_role: Dict[str, dict] = field(default_factory=dict)


class OpenRouterClient:
    def __init__(self, cache_dir: Path, models_snapshot: Path, api_key_env: str = "OPENROUTER_API_KEY",
                 max_attempts: int = 7, backoff_base_seconds: float = 5.0, backoff_cap_seconds: float = 120.0):
        self.cache_dir = Path(cache_dir)
        self.models_snapshot = Path(models_snapshot)
        self.api_key_env = api_key_env
        self.max_attempts = max_attempts
        self.backoff_base = backoff_base_seconds
        self.backoff_cap = backoff_cap_seconds
        self._supported: Optional[Dict[str, set]] = None
        self._client = None
        self._lock = threading.Lock()
        self.totals = Totals()

    # ------------------------------------------------------------ parameters
    def supported(self, model: str) -> set:
        with self._lock:
            if self._supported is None:
                try:
                    with urllib.request.urlopen(MODELS_URL, timeout=60) as r:
                        data = json.load(r)
                    self.models_snapshot.parent.mkdir(parents=True, exist_ok=True)
                    self.models_snapshot.write_text(json.dumps(data), encoding="utf-8")
                except OSError:
                    if not self.models_snapshot.exists():
                        raise
                    data = json.loads(self.models_snapshot.read_text(encoding="utf-8"))
                self._supported = {m["id"]: set(m.get("supported_parameters") or []) for m in data["data"]}
        if model not in self._supported:
            raise LLMError(f"{model!r} is not in OpenRouter's model list")
        return self._supported[model]

    def request_params(self, rc: RoleConfig, json_mode: bool) -> dict:
        sup = self.supported(rc.model)
        p: dict = {}
        if rc.temperature is not None and "temperature" in sup:
            p["temperature"] = rc.temperature
        if rc.seed is not None and "seed" in sup:
            p["seed"] = rc.seed
        if "max_completion_tokens" in sup:
            p["max_completion_tokens"] = rc.max_tokens
        elif "max_tokens" in sup:
            p["max_tokens"] = rc.max_tokens
        if json_mode and "response_format" in sup:
            p["response_format"] = {"type": "json_object"}
        if rc.reasoning:
            p["reasoning"] = {"effort": rc.reasoning}
        if rc.provider:
            p["provider"] = rc.provider
        return p

    # ------------------------------------------------------------ call
    def _openai(self, timeout: float):
        from openai import OpenAI
        key = os.environ.get(self.api_key_env)
        if not key:
            raise LLMError(f"{self.api_key_env} is not set")
        return OpenAI(base_url=BASE_URL, api_key=key, timeout=timeout, max_retries=0)

    def chat(self, messages: List[dict], rc: RoleConfig, *, role: str, prompt_hash: str,
             json_mode: bool, variant: Optional[str] = None, force: bool = False) -> Response:
        params = self.request_params(rc, json_mode)
        key = hashlib.sha256(json.dumps([messages, rc.model, params, prompt_hash, variant],
                                        sort_keys=True).encode("utf-8")).hexdigest()[:24]
        cdir = self.cache_dir / role
        cpath = cdir / f"{key}.json"
        if cpath.exists() and not force:
            c = json.loads(cpath.read_text(encoding="utf-8"))
            self._add(role, c.get("usage"), cached=True)
            return Response(c["text"], True, 0.0, c["params"], c.get("served_model"), c.get("usage"),
                            c.get("finish_reason", "stop"), key, c.get("served_provider"))

        client = self._openai(rc.timeout_seconds)
        extra = {k: v for k, v in params.items() if k in ("reasoning", "provider")}
        extra["usage"] = {"include": True}
        sdk = {k: v for k, v in params.items() if k not in ("reasoning", "provider")}
        started = time.time()
        if rc.loop_guard:
            completion = self._stream(client, rc, messages, extra, sdk, role, cpath, params, prompt_hash,
                                      variant, started)
        else:
            completion = self._create(client, rc, messages, extra, sdk)
        elapsed = round(time.time() - started, 1)
        if not completion.choices:
            with self._lock:
                self.totals.failures += 1
            raise LLMError(f"{rc.model!r}: no choices returned")
        choice = completion.choices[0]
        text = choice.message.content or ""
        finish = getattr(choice, "finish_reason", None) or "unknown"
        usage = completion.usage.model_dump() if getattr(completion, "usage", None) else None
        served_provider = getattr(completion, "provider", None) or (getattr(completion, "model_extra", None) or {}).get("provider")
        pinned = (rc.provider or {}).get("order") or []
        provider_mismatch = bool(pinned) and served_provider is not None and \
            not any(str(p).lower() in str(served_provider).lower() for p in pinned)
        record = {"text": text, "model": rc.model, "served_model": getattr(completion, "model", None),
                  "served_provider": served_provider, "provider_mismatch": provider_mismatch,
                  "params": params, "prompt_hash": prompt_hash, "variant": variant, "finish_reason": finish,
                  "usage": usage, "seconds": elapsed, "messages_sha256":
                  hashlib.sha256(json.dumps(messages).encode()).hexdigest()}
        cdir.mkdir(parents=True, exist_ok=True)
        if finish == "length" or not text.strip():
            failed = cdir / "failed"
            failed.mkdir(exist_ok=True)
            record["reasoning_tail"] = str(getattr(choice.message, "reasoning", "") or "")[-20000:]
            (failed / cpath.name).write_text(json.dumps(record, indent=2), encoding="utf-8")
            self._add(role, usage, cached=False)
            with self._lock:
                self.totals.failures += 1
            raise LLMError(f"{rc.model!r}: finish_reason={finish!r}, {len(text)} chars; saved to failed/")
        cpath.write_text(json.dumps(record, indent=2), encoding="utf-8")
        self._add(role, usage, cached=False)
        if provider_mismatch:
            with self._lock:
                self.totals.provider_mismatches += 1
        with self._lock:
            self.totals.served_providers[str(served_provider)] = self.totals.served_providers.get(str(served_provider), 0) + 1
        return Response(text, False, elapsed, params, record["served_model"], usage, finish, key, served_provider)

    def _stream(self, client, rc, messages, extra, sdk, role, cpath, params, prompt_hash, variant, started):
        """Streamed call for chat(): collects content / reasoning; every 1000 new reasoning characters checks
        reasoning_loops() and, on a loop, closes the stream, saves the reasoning to failed/ and raises
        LLMError (the caller's own attempts then apply). Returns an object shaped like a completion."""
        from types import SimpleNamespace as NS
        stream = self._create(client, rc, messages, extra, sdk, stream=True)
        content, reasoning, rlen, checked = [], [], 0, 0
        finish = usage = provider = model = None
        try:
            for chunk in stream:
                mx = getattr(chunk, "model_extra", None) or {}
                provider = getattr(chunk, "provider", None) or mx.get("provider") or provider
                model = getattr(chunk, "model", None) or model
                if getattr(chunk, "usage", None) is not None:
                    u = chunk.usage
                    usage = u.model_dump() if hasattr(u, "model_dump") else dict(u)
                for ch in getattr(chunk, "choices", None) or []:
                    d = getattr(ch, "delta", None)
                    if d is not None:
                        if getattr(d, "content", None):
                            content.append(d.content)
                        r = getattr(d, "reasoning", None) or (getattr(d, "model_extra", None) or {}).get("reasoning")
                        if r:
                            reasoning.append(r)
                            rlen += len(r)
                    if getattr(ch, "finish_reason", None):
                        finish = ch.finish_reason
                if rlen - checked >= 1000:
                    checked = rlen
                    text = "".join(reasoning)
                    if reasoning_loops(text):
                        secs = round(time.time() - started, 1)
                        failed = self.cache_dir / role / "failed"
                        failed.mkdir(parents=True, exist_ok=True)
                        (failed / cpath.name).write_text(json.dumps({
                            "model": rc.model, "served_provider": provider, "params": params,
                            "prompt_hash": prompt_hash, "variant": variant, "finish_reason": "loop_aborted",
                            "usage": None, "usage_note": "stream closed before the end: tokens not reported",
                            "seconds": secs, "reasoning_chars": rlen, "reasoning_tail": text[-20000:]},
                            indent=2), encoding="utf-8")
                        with self._lock:
                            self.totals.failures += 1
                            self.totals.loops_aborted += 1
                            self.totals.loop_seconds += secs
                        raise LLMError(f"{rc.model!r}: reasoning loop detected after {rlen} chars ({secs}s); "
                                       f"stream stopped, saved to failed/")
        finally:
            close = getattr(stream, "close", None)
            if close:
                try:
                    close()
                except Exception:
                    pass
        msg = NS(content="".join(content), reasoning="".join(reasoning))
        usage_obj = NS(model_dump=lambda: usage) if usage is not None else None
        return NS(choices=[NS(message=msg, finish_reason=finish)], usage=usage_obj, provider=provider,
                  model=model, model_extra={})

    def _create(self, client, rc: RoleConfig, messages, extra, sdk, tools=None, tool_choice=None, stream=False):
        """One API call with back-off retries on rate limits / server errors / timeouts."""
        last_exc, attempt = None, 0
        for attempt in range(self.max_attempts):
            try:
                kw = dict(model=rc.model, messages=messages, extra_body=extra, **sdk)
                if tools:
                    kw["tools"] = tools
                if tool_choice is not None:
                    kw["tool_choice"] = tool_choice
                if stream:
                    kw["stream"] = True
                return client.chat.completions.create(**kw)
            except Exception as e:
                last_exc = e
                if not _retryable(e) or attempt == self.max_attempts - 1:
                    break
                wait = self._wait(attempt, e)
                with self._lock:
                    self.totals.retries += 1
                    self.totals.seconds_waiting += wait
                time.sleep(wait)
        with self._lock:
            self.totals.failures += 1
        raise LLMError(f"{rc.model!r}: API error after {attempt + 1} attempts: {last_exc!r}")

    def chat_tools(self, messages: List[dict], tools: List[dict], rc: RoleConfig, *, role: str,
                   prompt_hash: str, force: bool = False, tool_choice=None) -> "ToolTurn":
        """One turn of a tool-calling conversation; cached like chat() (key includes the tools).
        tool_choice: None (not sent) or an OpenAI tool_choice value, e.g. a named function to force."""
        params = self.request_params(rc, json_mode=False)
        key_parts = [messages, tools, rc.model, params, prompt_hash]
        if tool_choice is not None:            # appended only when set, so existing cache keys stay valid
            key_parts.append(tool_choice)
        key = hashlib.sha256(json.dumps(key_parts, sort_keys=True).encode("utf-8")).hexdigest()[:24]
        cdir = self.cache_dir / role
        cpath = cdir / f"{key}.json"
        if cpath.exists() and not force:
            c = json.loads(cpath.read_text(encoding="utf-8"))
            self._add(role, c.get("usage"), cached=True)
            return ToolTurn(c["message"], c["tool_calls"], c["finish_reason"], c.get("usage"), 0.0, c["params"],
                            True, c.get("served_provider"), key, c.get("reasoning_chars", 0))
        client = self._openai(rc.timeout_seconds)
        extra = {k: v for k, v in params.items() if k in ("reasoning", "provider")}
        extra["usage"] = {"include": True}
        sdk = {k: v for k, v in params.items() if k not in ("reasoning", "provider")}
        started = time.time()
        completion = self._create(client, rc, messages, extra, sdk, tools=tools, tool_choice=tool_choice)
        elapsed = round(time.time() - started, 1)
        if not completion.choices:
            with self._lock:
                self.totals.failures += 1
            raise LLMError(f"{rc.model!r}: no choices returned")
        choice = completion.choices[0]
        msg = choice.message
        calls = [{"id": c.id, "name": c.function.name, "arguments": c.function.arguments or "{}"}
                 for c in (msg.tool_calls or [])]
        message = {"role": "assistant", "content": msg.content or ""}
        if calls:
            message["tool_calls"] = [{"id": c["id"], "type": "function",
                                      "function": {"name": c["name"], "arguments": c["arguments"]}} for c in calls]
        finish = getattr(choice, "finish_reason", None) or "unknown"
        usage = completion.usage.model_dump() if getattr(completion, "usage", None) else None
        served_provider = getattr(completion, "provider", None) or (getattr(completion, "model_extra", None) or {}).get("provider")
        reasoning = str(getattr(msg, "reasoning", "") or "")
        record = {"message": message, "tool_calls": calls, "finish_reason": finish, "usage": usage,
                  "params": params, "served_provider": served_provider, "model": rc.model,
                  "prompt_hash": prompt_hash, "seconds": elapsed, "reasoning_chars": len(reasoning)}
        cdir.mkdir(parents=True, exist_ok=True)
        self._add(role, usage, cached=False)
        with self._lock:
            self.totals.served_providers[str(served_provider)] = self.totals.served_providers.get(str(served_provider), 0) + 1
            pinned = (rc.provider or {}).get("order") or []
            if pinned and served_provider is not None and not any(str(p).lower() in str(served_provider).lower() for p in pinned):
                self.totals.provider_mismatches += 1
        if finish == "length" or (not calls and not (msg.content or "").strip()):
            failed = cdir / "failed"
            failed.mkdir(exist_ok=True)
            record["reasoning_tail"] = reasoning[-20000:]
            (failed / cpath.name).write_text(json.dumps(record, indent=2), encoding="utf-8")
            with self._lock:
                self.totals.failures += 1
            raise LLMError(f"{rc.model!r}: finish_reason={finish!r}, no usable answer; saved to failed/")
        cpath.write_text(json.dumps(record, indent=2), encoding="utf-8")
        return ToolTurn(message, calls, finish, usage, elapsed, params, False, served_provider, key, len(reasoning))

    def _wait(self, attempt: int, exc: Exception) -> float:
        """Exponential back-off with +-20% jitter (5, 10, 20, 40, 80, 120 s by default);
        a provider 'retry-after' header, if present and longer, is used instead."""
        wait = min(self.backoff_cap, self.backoff_base * (2 ** attempt))
        wait *= random.uniform(0.8, 1.2)
        try:
            ra = getattr(getattr(exc, "response", None), "headers", {}).get("retry-after")
            if ra is not None:
                wait = max(wait, min(float(ra), self.backoff_cap))
        except (TypeError, ValueError, AttributeError):
            pass
        return round(wait, 1)

    def _add(self, role: str, usage: Optional[dict], cached: bool) -> None:
        with self._lock:
            t = self.totals
            r = t.by_role.setdefault(role, {"calls": 0, "cached_calls": 0, "prompt_tokens": 0,
                                            "completion_tokens": 0, "cost_usd": 0.0})
            t.calls += 1
            r["calls"] += 1
            if cached:
                t.cached_calls += 1
                r["cached_calls"] += 1
                return                       # cached answers cost nothing now
            if not usage:
                return
            pt = usage.get("prompt_tokens") or 0
            ct = usage.get("completion_tokens") or 0
            rt = ((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
            cost = usage.get("cost") or 0.0
            t.prompt_tokens += pt
            t.completion_tokens += ct
            t.reasoning_tokens += rt
            t.cost_usd += cost
            r["prompt_tokens"] += pt
            r["completion_tokens"] += ct
            r["cost_usd"] += cost
