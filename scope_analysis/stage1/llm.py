"""Model access for Stage 1: the existing OpenRouter transport and cache,
with Stage 1's own prompts and its own cache directory."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

DEFAULT_MODEL = "anthropic/claude-sonnet-4.5"


@dataclass
class LLMSettings:
    model: str = DEFAULT_MODEL
    reasoning_effort: str | None = None
    max_tokens: int = 8000
    cache_dir: Path = Path("cache") / "scope" / "llm"
    force: bool = False


@dataclass
class Completion:
    text: str
    model: str
    cached: bool
    prompt_sha256: str
    response_sha256: str


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# Provider-side failures (not our token cap) are usually transient: retry once.
TRANSIENT = ("finish_reason='error'", "returned no choices")
RETRY_WAIT_SECONDS = 15


def complete(prompt: str, *, system: str, prompt_version: str, settings: LLMSettings,
             transport: Callable | None = None, variant: str | None = None) -> Completion:
    if transport is None:
        from intent_comparison.transport import call_openrouter as transport
    for attempt in (1, 2):
        try:
            response = transport(
                prompt, system=system, model=settings.model,
                reasoning_effort=settings.reasoning_effort, prompt_version=prompt_version,
                cache_dir=Path(settings.cache_dir), max_tokens=settings.max_tokens,
                force=settings.force, variant=variant,
            )
            break
        except RuntimeError as exc:
            if attempt == 2 or not any(marker in str(exc) for marker in TRANSIENT):
                raise
            import sys
            import time
            print(f"   (provider error, retrying once in {RETRY_WAIT_SECONDS}s: {exc})",
                  file=sys.stderr)
            time.sleep(RETRY_WAIT_SECONDS)
    return Completion(text=response.text, model=settings.model, cached=response.cached,
                      prompt_sha256=sha256(system + "\n" + prompt),
                      response_sha256=sha256(response.text))
