"""request_params sends temperature/seed/token limit only where supported.
Supported lists copied from OpenRouter /api/v1/models on 2026-11-09."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stage_a"))

import llm  # noqa: E402

llm._SUPPORTED = {
    "openai/gpt-6-astra": {"include_reasoning", "max_completion_tokens", "max_tokens", "reasoning",
                           "reasoning_effort", "response_format", "seed", "structured_outputs",
                           "tool_choice", "tools", "verbosity"},
    "anthropic/claude-opus-5.5": {"include_reasoning", "max_completion_tokens", "max_tokens",
                                  "reasoning", "reasoning_effort", "response_format", "stop",
                                  "structured_outputs", "tool_choice", "tools", "verbosity"},
    "z-ai/glm-5.3": {"max_tokens", "reasoning", "response_format", "seed", "temperature", "tools"},
    "deepseek/deepseek-v4.1-flash-1017": {"max_completion_tokens", "max_tokens", "reasoning",
                                          "response_format", "seed", "temperature", "tools"},
}


def test_astra_no_temperature_seed_sent():
    p = llm.request_params("openai/gpt-6-astra", "high", 32000, 1)
    assert "temperature" not in p and p["seed"] == 1 and p["max_completion_tokens"] == 32000


def test_opus_no_temperature_no_seed():
    p = llm.request_params("anthropic/claude-opus-5.5", "high", 32000, 1)
    assert "temperature" not in p and "seed" not in p


def test_glm_uses_max_tokens():
    p = llm.request_params("z-ai/glm-5.3", "high", 32000, None)
    assert p["temperature"] == 0 and p["max_tokens"] == 32000 and "max_completion_tokens" not in p


def test_deepseek_temperature_zero():
    p = llm.request_params("deepseek/deepseek-v4.1-flash-1017", "high", 32000, None)
    assert p["temperature"] == 0 and "seed" not in p
