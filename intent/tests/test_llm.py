from __future__ import annotations

import json

import pytest

from intent import llm


def test_empty_completion_is_not_cached(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "_openrouter", lambda *args, **kwargs: "")

    with pytest.raises(RuntimeError, match="empty completion.*Increase --max-tokens"):
        llm.call(
            "prompt",
            model="vendor/model",
            provider="openrouter",
            cache_dir=tmp_path,
            max_tokens=16000,
        )

    assert list(tmp_path.iterdir()) == []


def test_legacy_empty_cache_is_ignored_and_replaced(monkeypatch, tmp_path):
    path = tmp_path / (
        llm.cache_key("prompt", "vendor/model", system="system") + ".json"
    )
    path.write_text(
        json.dumps({"text": "", "model": "vendor/model"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        llm,
        "_openrouter",
        lambda *args, **kwargs: '{"intent": "fixed"}',
    )

    response = llm.call(
        "prompt",
        model="vendor/model",
        provider="openrouter",
        cache_dir=tmp_path,
        system="system",
    )

    assert response.cached is False
    assert response.text == '{"intent": "fixed"}'
    assert json.loads(path.read_text(encoding="utf-8"))["text"] == response.text
