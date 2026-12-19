"""Call the model, with caching.

DETERMINISM
-----------
Temperature 0 and a cache keyed on the exact prompt bytes plus the model id
plus the prompt version. Two consequences worth having:

  * re-running an instance costs nothing and returns the same text, so a
    result you quote in a writeup is the result you can reproduce
  * changing the prompt changes the key, so you cannot accidentally compare a
    v1 answer against a v2 answer

Temperature 0 is not a guarantee of identical output. Run `--repeat 3` on a
few instances early: if the verdict flips between runs, the questions are
underspecified and need tightening before anything is scored.

PROVIDERS
---------
OpenRouter, Anthropic or OpenAI. The provider is chosen by which key is set,
or forced with `--provider`. OpenRouter is tried first when OPENROUTER_API_KEY
is present, because it reaches every model through one key -- useful when the
point is to compare models rather than to ship against one.

No key is ever written to the cache.

MODEL IDS
---------
OpenRouter namespaces its ids by vendor:

    anthropic/claude-sonnet-4.5
    openai/gpt-5.1
    google/gemini-2.5-pro
    deepseek/deepseek-chat

Direct Anthropic and OpenAI use their own bare ids (claude-sonnet-4-6,
gpt-5.1). A bare id sent to OpenRouter is rejected, so `--provider` and
`--model` need to agree; the caller checks and says so rather than failing
inside an HTTP error.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from .prompt import PROMPT_VERSION, SYSTEM


@dataclass
class Response:
    text: str
    model: str
    cached: bool
    seconds: float


def cache_key(
    prompt: str,
    model: str,
    reasoning_effort: str | None = None,
    prompt_version: str = PROMPT_VERSION,
    system: str = SYSTEM,
    cache_variant: str | None = None,
) -> str:
    digest = hashlib.sha256(
        "|".join([
            prompt, model, prompt_version, reasoning_effort or "-", system,
            cache_variant or "-",
        ]).encode("utf-8")
    ).hexdigest()
    return digest[:20]


def choose_provider(model: str, forced: str | None = None) -> str:
    """OpenRouter if its key is set, else infer from the model id."""
    if forced:
        return forced
    if os.environ.get("OPENROUTER_API_KEY"):
        return "openrouter"
    if model.startswith("claude"):
        return "anthropic"
    if model.startswith(("gpt", "o1", "o3", "o4")):
        return "openai"
    raise ValueError(
        f"cannot infer a provider for model {model!r}. "
        "Set OPENROUTER_API_KEY, or pass --provider."
    )


def call(
    prompt: str,
    model: str = "anthropic/claude-sonnet-4.5",
    cache_dir: Path | str = "cache/intent",
    max_tokens: int = 8000,
    force: bool = False,
    provider: str | None = None,
    reasoning_effort: str | None = None,
    prompt_version: str = PROMPT_VERSION,
    system: str = SYSTEM,
    cache_variant: str | None = None,
) -> Response:
    provider = choose_provider(model, provider)

    if provider == "openrouter" and "/" not in model:
        raise ValueError(
            f"OpenRouter model ids are namespaced by vendor; {model!r} is not.\n"
            f"Try: anthropic/{model}  or  openai/{model}"
        )
    if provider != "openrouter" and "/" in model:
        raise ValueError(
            f"{model!r} is an OpenRouter id but the provider is {provider!r}.\n"
            "Set OPENROUTER_API_KEY, or use the bare model id."
        )

    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"{cache_key(prompt, model, reasoning_effort, prompt_version, system, cache_variant)}.json"

    if path.exists() and not force:
        payload = json.loads(path.read_text(encoding="utf-8"))
        # Do not let an old budget-exhausted response permanently poison this
        # prompt's cache entry. Reasoning models can return no visible content
        # when their completion budget is spent before the final answer.
        if payload.get("text", "").strip():
            return Response(payload["text"], payload["model"], True, 0.0)

    started = time.time()
    if provider == "openrouter":
        text = _openrouter(prompt, model, max_tokens, reasoning_effort, system)
    elif provider == "anthropic":
        text = _anthropic(prompt, model, max_tokens, system)
    elif provider == "openai":
        text = _openai(prompt, model, max_tokens, system)
    else:
        raise ValueError(f"unknown provider: {provider!r}")
    elapsed = time.time() - started

    if not text.strip():
        raise RuntimeError(
            f"{provider} returned an empty completion for {model!r} "
            f"(max_completion_tokens={max_tokens}). Increase --max-tokens and "
            "retry; the empty response was not cached."
        )

    path.write_text(json.dumps({
        "text": text, "model": model, "provider": provider,
        "reasoning_effort": reasoning_effort,
        "prompt_version": prompt_version,
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "seconds": round(elapsed, 1),
    }, indent=2), encoding="utf-8")
    return Response(text, model, False, elapsed)


def _openrouter(prompt: str, model: str, max_tokens: int,
                reasoning_effort: str | None = None, system: str = SYSTEM) -> str:
    """OpenRouter speaks the OpenAI chat API, at a different base URL."""
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("pip install openai") from exc
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("set OPENROUTER_API_KEY")

    client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=key)
    extra = {}
    if reasoning_effort:
        # Several models default to no reasoning. On django-14434 the finding
        # that matters -- that a callee-side fix is bypassed by a subclass
        # override while a caller-side fix is not -- needs actual reasoning,
        # not a fast-path summary.
        extra["reasoning"] = {"effort": reasoning_effort}
    completion = client.chat.completions.create(
        model=model,
        temperature=0,
        max_completion_tokens=max_tokens,
        extra_body=extra or None,
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": prompt}],
    )
    if not completion.choices:
        raise RuntimeError(f"OpenRouter returned no choices for {model!r}")
    return completion.choices[0].message.content or ""


def _anthropic(prompt: str, model: str, max_tokens: int, system: str = SYSTEM) -> str:
    try:
        import anthropic
    except ImportError as exc:
        raise RuntimeError("pip install anthropic") from exc
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError("set ANTHROPIC_API_KEY")

    client = anthropic.Anthropic()
    message = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        temperature=0,
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    return "\n".join(block.text for block in message.content
                     if getattr(block, "type", None) == "text")


def _openai(prompt: str, model: str, max_tokens: int, system: str = SYSTEM) -> str:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("pip install openai") from exc
    if not os.environ.get("OPENAI_API_KEY"):
        raise RuntimeError("set OPENAI_API_KEY")

    client = OpenAI()
    completion = client.chat.completions.create(
        model=model,
        temperature=0,
        max_tokens=max_tokens,
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": prompt}],
    )
    return completion.choices[0].message.content or ""


def extract_json(text: str) -> dict | None:
    """Get the JSON object out of a response.

    Models asked for "JSON and nothing else" still sometimes wrap it in a
    fence or add a sentence. Three attempts, cheapest first, rather than
    failing on a formatting habit.
    """
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    if "```" in text:
        for chunk in text.split("```")[1::2]:
            chunk = chunk.removeprefix("json").strip()
            try:
                return json.loads(chunk)
            except json.JSONDecodeError:
                continue

    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            pass
    return None


# kept for compatibility with the prose+JSON mode
extract_json_block = extract_json
