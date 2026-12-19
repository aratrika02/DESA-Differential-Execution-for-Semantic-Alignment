"""OpenRouter client with a mocked API (no network)."""
from types import SimpleNamespace

from fault_localization.llm import OpenRouterClient, RoleConfig


class FakeCompletion(SimpleNamespace):
    pass


def make_client(tmp_path, served="Modal"):
    c = OpenRouterClient(tmp_path / "cache", tmp_path / "models.json")
    c._supported = {"qwen/qwen4-35b-a3b": {"temperature", "seed", "max_tokens", "max_completion_tokens",
                                           "response_format", "reasoning"}}
    sent = []

    class Completions:
        def create(self, **kw):
            sent.append(kw)
            return FakeCompletion(
                choices=[SimpleNamespace(message=SimpleNamespace(content="42", reasoning=""), finish_reason="stop")],
                usage=SimpleNamespace(model_dump=lambda: {"prompt_tokens": 10, "completion_tokens": 2, "cost": 0.001}),
                model="qwen/qwen4-35b-a3b", provider=served)

    c._openai = lambda timeout: SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    return c, sent


PIN = {"order": ["modal"], "allow_fallbacks": False}


def test_params_provider_and_cache(tmp_path):
    c, sent = make_client(tmp_path)
    rc = RoleConfig(model="qwen/qwen4-35b-a3b", reasoning="none", max_tokens=100, provider=PIN)
    r = c.chat([{"role": "user", "content": "x"}], rc, role="scorer", prompt_hash="h", json_mode=False)
    kw = sent[0]
    assert kw["extra_body"]["reasoning"] == {"effort": "none"}
    assert kw["extra_body"]["provider"] == PIN
    assert kw["temperature"] == 0 and kw["max_completion_tokens"] == 100 and "response_format" not in kw
    assert r.served_provider == "Modal" and c.totals.provider_mismatches == 0
    r2 = c.chat([{"role": "user", "content": "x"}], rc, role="scorer", prompt_hash="h", json_mode=False)
    assert r2.cached and r2.served_provider == "Modal" and len(sent) == 1
    assert c.totals.served_providers == {"Modal": 1}


def test_mismatch_flagged(tmp_path):
    c, _ = make_client(tmp_path, served="DeepInfra")
    rc = RoleConfig(model="qwen/qwen4-35b-a3b", reasoning="high", provider=PIN)
    c.chat([{"role": "user", "content": "y"}], rc, role="searcher", prompt_hash="h", json_mode=True)
    assert c.totals.provider_mismatches == 1


class Err429(Exception):
    status_code = 429

    def __init__(self):
        super().__init__("rate limited")
        self.response = SimpleNamespace(headers={})


class Err400(Exception):
    status_code = 400


def _client_with_failures(tmp_path, failures):
    c, sent = make_client(tmp_path)
    c.backoff_base, c.backoff_cap = 0.01, 0.02
    real = c._openai

    def flaky(timeout):
        inner = real(timeout)

        class Completions:
            def create(self, **kw):
                if failures:
                    raise failures.pop(0)
                return inner.chat.completions.create(**kw)
        return SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    c._openai = flaky
    return c


def test_backoff_retries_then_succeeds(tmp_path):
    c = _client_with_failures(tmp_path, [Err429(), Err429()])
    rc = RoleConfig(model="qwen/qwen4-35b-a3b", provider=PIN)
    r = c.chat([{"role": "user", "content": "z"}], rc, role="scorer", prompt_hash="h", json_mode=False)
    assert r.text == "42" and c.totals.retries == 2 and c.totals.failures == 0


def test_bad_request_not_retried(tmp_path):
    import pytest
    from fault_localization.llm import LLMError
    c = _client_with_failures(tmp_path, [Err400()])
    with pytest.raises(LLMError):
        c.chat([{"role": "user", "content": "w"}], RoleConfig(model="qwen/qwen4-35b-a3b"), role="scorer",
               prompt_hash="h", json_mode=False)
    assert c.totals.retries == 0 and c.totals.failures == 1


def test_gives_up_after_max_attempts(tmp_path):
    import pytest
    from fault_localization.llm import LLMError
    c = _client_with_failures(tmp_path, [Err429() for _ in range(10)])
    c.max_attempts = 3
    with pytest.raises(LLMError):
        c.chat([{"role": "user", "content": "v"}], RoleConfig(model="qwen/qwen4-35b-a3b"), role="scorer",
               prompt_hash="h", json_mode=False)
    assert c.totals.retries == 2
