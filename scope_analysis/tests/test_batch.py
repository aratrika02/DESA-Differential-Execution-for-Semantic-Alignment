"""Batch runner: order, failure handling, resume, summary (stages stubbed)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from scope_analysis import batch


def opts(tmp_path: Path, **kw):
    base = dict(batch_file=tmp_path / "seeds" / "batch_09_intent.txt", stages="0-3",
                resume=False, dry_run=False, work=tmp_path / "work",
                outputs=tmp_path / "outputs", log_dir=tmp_path / "logs", cache=tmp_path / "cache",
                codeql=None, stage1_codeql=False, model="m", reasoning="high", max_tokens=100)
    base.update(kw)
    return SimpleNamespace(**base)


def setup(tmp_path: Path, ids=("a__a-1", "b__b-2")) -> None:
    (tmp_path / "seeds").mkdir()
    (tmp_path / "seeds" / "batch_09_intent.txt").write_text("\n".join(ids) + "\n# note\n")
    for i in ids:
        (tmp_path / "work" / i).mkdir(parents=True)


class Stub:
    """Pretends to be the CLI: writes each stage's outputs, or fails on request."""

    def __init__(self, o, fail=()):
        self.o, self.fail, self.calls = o, set(fail), []

    def __call__(self, argv):
        command, iid = argv[6], argv[7]
        stage = {"run": 0, "stage0": "0b", "stage1": 1, "stage2": 2, "stage3": 3}[command]
        self.calls.append((iid, stage))
        if (iid, stage) in self.fail:
            return 1
        if stage == 3:
            path = Path(self.o.outputs) / "scope" / iid / "scope_alignment.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"verdict": "both_aligned", "verdict_source": "judge",
                                        "rule": {"verdict": "both_aligned"},
                                        "judge": {"runs": [], "reason": "both orderings agree"},
                                        "judge_agrees_with_rule": True}))
            return 0
        if stage == "0b":
            return 0
        for p in batch.stage_outputs(stage, iid, Path(self.o.outputs)):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("{}")
        return 0


def test_runs_every_stage_in_order_and_writes_a_summary(tmp_path, monkeypatch):
    setup(tmp_path)
    o = opts(tmp_path)
    stub = Stub(o)
    monkeypatch.setattr(batch, "_call_cli", stub)
    assert batch.run_batch(o) == 0
    assert stub.calls == [("a__a-1", 0), ("a__a-1", "0b"), ("a__a-1", 1), ("a__a-1", 2),
                          ("a__a-1", 3), ("b__b-2", 0), ("b__b-2", "0b"), ("b__b-2", 1),
                          ("b__b-2", 2), ("b__b-2", 3)]
    out = tmp_path / "outputs" / "batches" / "batch_09_intent"
    status = json.loads((out / "status.json").read_text())
    assert all(status[i][f"stage{s}"]["status"] == "ok" for i in status for s in range(4))
    assert "both_aligned" in (out / "summary.md").read_text()
    assert (out / "summary.csv").read_text().startswith("instance,stage0")


def test_a_failed_stage_skips_that_instance_only(tmp_path, monkeypatch):
    setup(tmp_path)
    o = opts(tmp_path)
    stub = Stub(o, fail={("a__a-1", 1)})
    monkeypatch.setattr(batch, "_call_cli", stub)
    assert batch.run_batch(o) == 1
    status = json.loads((tmp_path / "outputs" / "batches" / "batch_09_intent" /
                         "status.json").read_text())
    assert status["a__a-1"]["stage1"]["status"] == "failed"
    assert status["a__a-1"]["stage2"]["status"] == "skipped"
    assert status["a__a-1"]["stage3"]["status"] == "skipped"
    assert status["b__b-2"]["stage3"]["status"] == "ok"


def test_missing_output_counts_as_failure(tmp_path, monkeypatch):
    setup(tmp_path, ids=("a__a-1",))
    o = opts(tmp_path, stages="2")
    monkeypatch.setattr(batch, "_call_cli", lambda argv: 0)       # claims success, writes nothing
    assert batch.run_batch(o) == 1


def test_resume_skips_done_stages_and_reruns_everything_after_a_rerun(tmp_path, monkeypatch):
    setup(tmp_path)
    o = opts(tmp_path)
    monkeypatch.setattr(batch, "_call_cli", Stub(o, fail={("b__b-2", 2)}))
    batch.run_batch(o)
    time.sleep(0.05)
    stub = Stub(o)
    monkeypatch.setattr(batch, "_call_cli", stub)
    assert batch.run_batch(opts(tmp_path, resume=True)) == 0
    assert stub.calls == [("b__b-2", 2), ("b__b-2", 3)]
    # an output changed outside the batch: that stage and the later ones run again
    p = tmp_path / "outputs" / "scope" / "a__a-1" / "expected_scope.json"
    time.sleep(0.05)
    p.write_text('{"changed": true}')
    stub = Stub(o)
    monkeypatch.setattr(batch, "_call_cli", stub)
    batch.run_batch(opts(tmp_path, resume=True))
    assert stub.calls == [("a__a-1", 1), ("a__a-1", 2), ("a__a-1", 3)]


def test_unprepared_ids_are_refused_before_anything_runs(tmp_path, monkeypatch):
    setup(tmp_path, ids=("a__a-1",))
    (tmp_path / "seeds" / "batch_09_intent.txt").write_text("a__a-1\nzz__zz-9\n")
    monkeypatch.setattr(batch, "_call_cli", lambda argv: pytest.fail("ran"))
    with pytest.raises(SystemExit, match="zz__zz-9"):
        batch.run_batch(opts(tmp_path))


def test_stage_selection_parsing():
    assert batch.parse_stages("0-3") == [0, 1, 2, 3]
    assert batch.parse_stages("2,3") == [2, 3]
    with pytest.raises(SystemExit):
        batch.parse_stages("4")


def test_a_stale_verdict_is_not_reported_after_a_failed_stage3(tmp_path):
    out = tmp_path / "outputs"
    path = out / "scope" / "a__a-1" / "scope_alignment.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"verdict": "gold_more_aligned"}))
    row = batch.summary_row("a__a-1", {"stage3": {"status": "failed"}}, out)
    assert row["verdict"] == "-" and "no current verdict" in row["checks"]


def test_provider_errors_are_retried_once(monkeypatch):
    from scope_analysis.stage1 import llm
    monkeypatch.setattr(llm, "RETRY_WAIT_SECONDS", 0)
    calls = []

    def flaky(prompt, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("OpenRouter returned an empty completion for 'm' (finish_reason='error')")
        return SimpleNamespace(text="ok", cached=False)
    out = llm.complete("p", system="s", prompt_version="v", settings=llm.LLMSettings(), transport=flaky)
    assert out.text == "ok" and len(calls) == 2

    def capped(prompt, **kw):
        raise RuntimeError("OpenRouter truncated the completion (finish_reason='length')")
    with pytest.raises(RuntimeError, match="length"):
        llm.complete("p", system="s", prompt_version="v", settings=llm.LLMSettings(), transport=capped)
