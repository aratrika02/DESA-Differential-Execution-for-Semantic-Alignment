"""`static_analysis.cli run/report/logs` are the same commands as scope_analysis.cli's."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import scope_analysis.cli as scope_cli
from static_analysis import cli as static_cli


def _prepare(work: Path, *ids: str) -> None:
    for instance_id in ids:
        (work / instance_id).mkdir(parents=True)
        (work / instance_id / "input_manifest.json").write_text(json.dumps({}))


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_run_instance(instance_id, **kwargs):
        seen.append((instance_id, kwargs))
        return Path(kwargs["log_root"]) / instance_id / "fake.log", 0

    monkeypatch.setattr(scope_cli, "run_instance", fake_run_instance)
    return seen


@pytest.mark.parametrize("entry", [static_cli.main, scope_cli.main])
def test_run_reaches_the_same_runner_with_the_same_options(tmp_path, calls, entry):
    _prepare(tmp_path / "work", "django__django-1")
    status = entry(["--work", str(tmp_path / "work"), "--outputs", str(tmp_path / "out"),
                    "run", "django__django-1", "--steps", "extract,diff",
                    "--limit", "7", "--top", "3"])
    assert status == 0
    (instance_id, kwargs), = calls
    assert instance_id == "django__django-1"
    assert kwargs["steps"] == ("extract", "diff")
    assert kwargs["limit"] == 7 and kwargs["top"] == 3
    assert kwargs["cache"] == Path("cache")
    assert kwargs["log_root"] == Path("logs") / "scope"


def test_both_entry_points_build_identical_run_options(tmp_path, calls):
    _prepare(tmp_path / "work", "a__b-1")
    argv = ["--work", str(tmp_path / "work"), "run", "a__b-1"]
    static_cli.main(argv)
    scope_cli.main(argv)
    assert calls[0] == calls[1]


def test_run_refuses_unprepared_ids_before_running(tmp_path, calls):
    _prepare(tmp_path / "work", "a__b-1")
    with pytest.raises(SystemExit, match="not prepared"):
        static_cli.main(["--work", str(tmp_path / "work"), "run", "a__b-1", "#", "comment"])
    assert calls == []


def test_logs_reads_the_shared_log_folder(tmp_path, capsys):
    folder = tmp_path / "logs" / "a__b-1"
    folder.mkdir(parents=True)
    (folder / "20261008-120000.log").write_text("hello\n")
    (folder / "latest.log").write_text("hello\n")
    assert static_cli.main(["--log-dir", str(tmp_path / "logs"), "logs", "a__b-1"]) == 0
    assert capsys.readouterr().out == "hello\n"


def test_existing_step_commands_are_unchanged():
    for name in ("extract", "diff", "changed", "relations", "relate", "run", "report", "logs"):
        with pytest.raises(SystemExit) as exc:
            static_cli.main([name, "--help"])
        assert exc.value.code == 0
