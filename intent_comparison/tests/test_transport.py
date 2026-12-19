from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import pytest

from intent_comparison.transport import _cache_key, call_openrouter


class _FakeCompletions:
    def __init__(self, completion):
        self.completion = completion
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self.completion


def _install_openai(monkeypatch, completion):
    completions = _FakeCompletions(completion)

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=completions)

    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))
    return completions


def test_empty_completion_is_not_cached_and_reports_budget(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    completion = SimpleNamespace(
        choices=[SimpleNamespace(
            message=SimpleNamespace(content=""),
            finish_reason="length",
        )]
    )
    completions = _install_openai(monkeypatch, completion)

    with pytest.raises(RuntimeError, match="truncated the completion.*finish_reason='length'"):
        call_openrouter(
            "prompt",
            system="system",
            model="vendor/model",
            reasoning_effort="high",
            prompt_version="v1",
            cache_dir=tmp_path,
            max_tokens=16000,
        )

    assert completions.kwargs["max_completion_tokens"] == 16000
    assert completions.kwargs["response_format"] == {"type": "json_object"}
    assert "max_tokens" not in completions.kwargs
    assert [p for p in tmp_path.iterdir() if p.is_file()] == []  # nothing cached
    assert len(list((tmp_path / "failed").iterdir())) == 1      # kept for diagnosis


def test_legacy_empty_cache_is_ignored_and_replaced(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    cache_path = tmp_path / (
        _cache_key("prompt", "system", "vendor/model", "high", "v1", None)
        + ".json"
    )
    cache_path.write_text(json.dumps({"text": ""}), encoding="utf-8")
    completion = SimpleNamespace(
        choices=[SimpleNamespace(
            message=SimpleNamespace(content='{"ok": true}'),
            finish_reason="stop",
        )]
    )
    _install_openai(monkeypatch, completion)

    response = call_openrouter(
        "prompt",
        system="system",
        model="vendor/model",
        reasoning_effort="high",
        prompt_version="v1",
        cache_dir=tmp_path,
        max_tokens=16000,
    )

    assert response.text == '{"ok": true}'
    assert response.cached is False
    assert json.loads(cache_path.read_text(encoding="utf-8"))["text"] == '{"ok": true}'


def test_partial_length_completion_is_not_cached(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    completion = SimpleNamespace(
        choices=[SimpleNamespace(
            message=SimpleNamespace(content='{"arm_a": {'),
            finish_reason="length",
        )]
    )
    _install_openai(monkeypatch, completion)

    with pytest.raises(RuntimeError, match="truncated the completion"):
        call_openrouter(
            "prompt",
            system="system",
            model="vendor/model",
            reasoning_effort="high",
            prompt_version="v1",
            cache_dir=tmp_path,
            max_tokens=32768,
        )

    assert [p for p in tmp_path.iterdir() if p.is_file()] == []  # nothing cached
    assert len(list((tmp_path / "failed").iterdir())) == 1      # kept for diagnosis


def test_nonempty_cache_does_not_require_api_key(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    cache_path = tmp_path / (
        _cache_key("prompt", "system", "vendor/model", "high", "v1", None)
        + ".json"
    )
    cache_path.write_text(
        json.dumps({"text": '{"cached": true}'}),
        encoding="utf-8",
    )

    response = call_openrouter(
        "prompt",
        system="system",
        model="vendor/model",
        reasoning_effort="high",
        prompt_version="v1",
        cache_dir=tmp_path,
    )

    assert response.cached is True
    assert response.text == '{"cached": true}'


def test_timeout_becomes_runtime_error_and_nothing_is_cached(monkeypatch, tmp_path):
    import pytest
    from intent_comparison import transport

    class APITimeoutError(Exception):
        pass

    seen = {}

    class FakeOpenAI:
        def __init__(self, **kwargs):
            seen.update(kwargs)
            def create(**_):
                raise APITimeoutError("timed out")
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))

    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    with pytest.raises(RuntimeError, match="APITimeoutError"):
        transport.call_openrouter(
            "prompt", system="s", model="z-ai/glm-5.3", reasoning_effort="high",
            prompt_version="v1", cache_dir=tmp_path, max_tokens=100,
        )
    assert seen["timeout"] == transport.REQUEST_TIMEOUT_SECONDS
    assert seen["max_retries"] == 1
    assert [p for p in tmp_path.iterdir() if p.is_file()] == []
