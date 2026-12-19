"""Streaming loop guard in OpenRouterClient.chat() (fake stream, no API)."""
import json
from types import SimpleNamespace as NS

import pytest

from fault_localization.llm import LLMError, OpenRouterClient, RoleConfig, reasoning_loops


def chunk(reasoning=None, content=None, finish=None, usage=None):
    d = NS(content=content, reasoning=reasoning, model_extra={})
    return NS(choices=[NS(delta=d, finish_reason=finish)], usage=usage, provider="Modal", model="q", model_extra={})


class FakeStream:
    def __init__(self, chunks):
        self.chunks, self.closed, self.consumed = list(chunks), False, 0

    def __iter__(self):
        for c in self.chunks:
            self.consumed += 1
            yield c

    def close(self):
        self.closed = True


def client_with(tmp_path, stream):
    c = OpenRouterClient(tmp_path / "cache", tmp_path / "models.json")
    c._supported = {"q": {"temperature", "max_tokens", "response_format", "reasoning"}}
    seen = {}

    def create(**kw):
        seen.update(kw)
        return stream
    c._openai = lambda timeout: NS(chat=NS(completions=NS(create=create)))
    return c, seen


def test_reasoning_loops():
    para = "But if empty, maybe should be conclusion? They explicitly says regular step. Let's provide observation. " * 3
    assert reasoning_loops("x" * 50 + para * 3)
    assert not reasoning_loops(" ".join(f"thought {i} about file {i * 7}" for i in range(400)))
    assert not reasoning_loops(" " * 5000)                     # whitespace runs do not count


def test_loop_is_stopped_early(tmp_path):
    para = "Should I conclude now or give a regular step with empty actions? The format says regular step. "
    chunks = [chunk(reasoning=para) for _ in range(500)] + [chunk(content='{"a": 1}', finish="stop")]
    st = FakeStream(chunks)
    c, seen = client_with(tmp_path, st)
    with pytest.raises(LLMError, match="reasoning loop"):
        c.chat([{"role": "user", "content": "hi"}], RoleConfig(model="q", loop_guard=True), role="searcher",
               prompt_hash="h", json_mode=True)
    assert seen["stream"] is True and st.closed and st.consumed < 100
    assert c.totals.loops_aborted == 1 and c.totals.failures == 1
    rec = json.loads(next((tmp_path / "cache" / "searcher" / "failed").glob("*.json")).read_text())
    assert rec["finish_reason"] == "loop_aborted" and para in rec["reasoning_tail"]


def test_normal_streamed_answer_cached_like_before(tmp_path):
    chunks = [chunk(reasoning=f"step {i} looks at file_{i}.py and function f{i}. ") for i in range(300)]
    chunks += [chunk(content='{"bug_locations": []}'), chunk(finish="stop"),
               NS(choices=[], usage=NS(model_dump=lambda: {"completion_tokens": 5, "prompt_tokens": 3}),
                  provider="Modal", model="q", model_extra={})]
    c, seen = client_with(tmp_path, FakeStream(chunks))
    rc = RoleConfig(model="q", loop_guard=True)
    r = c.chat([{"role": "user", "content": "hi"}], rc, role="searcher", prompt_hash="h", json_mode=True)
    assert r.text == '{"bug_locations": []}' and r.finish_reason == "stop" and r.usage["completion_tokens"] == 5
    assert r.served_provider == "Modal" and not r.cached
    # the same request without the guard hits the same cache entry: the guard is not part of the key
    r2 = c.chat([{"role": "user", "content": "hi"}], RoleConfig(model="q"), role="searcher", prompt_hash="h",
                json_mode=True)
    assert r2.cached and r2.text == r.text


def test_length_failure_still_reported(tmp_path):
    chunks = [chunk(reasoning=f"new idea {i} ") for i in range(50)] + [chunk(finish="length")]
    c, _ = client_with(tmp_path, FakeStream(chunks))
    with pytest.raises(LLMError, match="finish_reason='length'"):
        c.chat([{"role": "user", "content": "hi"}], RoleConfig(model="q", loop_guard=True), role="searcher",
               prompt_hash="h", json_mode=True)
