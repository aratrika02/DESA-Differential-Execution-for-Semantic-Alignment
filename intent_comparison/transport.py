"""OpenRouter transport and cache for issue-grounded intent comparison."""

from __future__ import annotations

import hashlib
import json
import os
import time

REQUEST_TIMEOUT_SECONDS = 300
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Response:
    text: str
    cached: bool
    seconds: float


def _cache_key(
    prompt: str,
    system: str,
    model: str,
    reasoning_effort: str | None,
    prompt_version: str,
    variant: str | None,
) -> str:
    material = "|".join(
        [prompt, system, model, reasoning_effort or "-", prompt_version, variant or "-"]
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:20]


def call_openrouter(
    prompt: str,
    *,
    system: str,
    model: str,
    reasoning_effort: str | None,
    prompt_version: str,
    cache_dir: Path,
    max_tokens: int = 8000,
    force: bool = False,
    variant: str | None = None,
) -> Response:
    if "/" not in model:
        raise ValueError(f"OpenRouter model ids must be namespaced, got {model!r}")

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / (
        _cache_key(prompt, system, model, reasoning_effort, prompt_version, variant)
        + ".json"
    )
    if cache_path.exists() and not force:
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        # A reasoning model can exhaust its completion budget before emitting
        # any user-visible content. Older runs cached that empty string, which
        # made every later invocation fail without making a new request.
        if (
            cached.get("text", "").strip()
            and cached.get("finish_reason") != "length"
        ):
            return Response(cached["text"], True, 0.0)

    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY is not set")

    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("the openai package is required") from exc

    extra = {"reasoning": {"effort": reasoning_effort}} if reasoning_effort else None
    started = time.time()
    # Without a timeout the client waits ~10 min per attempt with 2 retries,
    # so one stuck GLM call blocked a batch for half an hour (2026-10-06).
    client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=key,
                    timeout=REQUEST_TIMEOUT_SECONDS, max_retries=1)
    try:
        completion = client.chat.completions.create(
            model=model,
            temperature=0,
            max_completion_tokens=max_tokens,
            response_format={"type": "json_object"},
            extra_body=extra,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        )
    except Exception as exc:  # openai.APITimeoutError and connection errors
        if type(exc).__name__ in {"APITimeoutError", "APIConnectionError"}:
            raise RuntimeError(
                f"OpenRouter call for {model!r} failed after "
                f"{time.time() - started:.0f}s ({type(exc).__name__}); nothing was "
                "cached. Retry, or use a lower --reasoning for this instance."
            ) from exc
        raise
    if not completion.choices:
        raise RuntimeError(f"OpenRouter returned no choices for {model!r}")
    choice = completion.choices[0]
    text = choice.message.content or ""
    elapsed = time.time() - started
    finish_reason = getattr(choice, "finish_reason", None) or "unknown"
    if finish_reason == "length" or not text.strip():
        # Keep what came back so a truncation can be diagnosed (looping in
        # hidden reasoning vs. in visible output). Never used as a result.
        debug_dir = cache_dir / "failed"
        debug_dir.mkdir(parents=True, exist_ok=True)
        usage = getattr(completion, "usage", None)
        (debug_dir / cache_path.name).write_text(json.dumps({
            "finish_reason": finish_reason,
            "max_completion_tokens": max_tokens,
            "usage": usage.model_dump() if hasattr(usage, "model_dump") else str(usage),
            "text_chars": len(text),
            "text_head": text[:4000],
            "text_tail": text[-4000:],
            "reasoning": str(getattr(choice.message, "reasoning", "") or "")[-20000:],
            "seconds": round(elapsed, 1),
        }, indent=2), encoding="utf-8")
    if finish_reason == "length":
        raise RuntimeError(
            f"OpenRouter truncated the completion for {model!r} "
            f"(finish_reason='length', max_completion_tokens={max_tokens}). "
            "The partial response was not cached; it was saved under "
            f"{cache_dir / 'failed' / cache_path.name} for diagnosis."
        )
    if not text.strip():
        raise RuntimeError(
            f"OpenRouter returned an empty completion for {model!r} "
            f"(finish_reason={finish_reason!r}, max_completion_tokens={max_tokens}). "
            "Increase --max-tokens and retry; the empty response was not cached."
        )
    cache_path.write_text(
        json.dumps(
            {
                "text": text,
                "model": model,
                "reasoning_effort": reasoning_effort,
                "prompt_version": prompt_version,
                "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
                "finish_reason": finish_reason,
                "seconds": round(elapsed, 1),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return Response(text, False, elapsed)


def extract_json(text: str) -> dict | None:
    text = text.strip()
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        pass
    if "```" in text:
        for chunk in text.split("```")[1::2]:
            chunk = chunk.removeprefix("json").strip()
            try:
                value = json.loads(chunk)
                if isinstance(value, dict):
                    return value
            except json.JSONDecodeError:
                continue
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            value = json.loads(text[start:end + 1])
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            pass
    return None
