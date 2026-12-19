"""Saved run logs and the plain-text Stage 0 report."""

from __future__ import annotations

import json
from pathlib import Path

from scope_analysis import cli as scope_cli
from scope_analysis import runlog


PAYLOAD = {
    "arm": "gold",
    "file_changes": [{"path": "pkg/m.py"}],
    "edited_symbols": [{
        "stable_id": "pkg.m|pkg.m.C|pkg.m.C.f|function|method|0", "qname": "pkg.m.C.f",
        "module": "pkg.m", "change": "modified", "definition_role": "method",
        "facets": ["body"],
    }],
    "documentation_only_symbols": [],
    "formatting_only_symbols": [],
    "edit_sites": [{"kind": "file_scope", "after_span": {"file": "pkg/m.py", "start_line": 3,
                                                        "end_line": 3},
                    "before_span": None, "edit_nature": "code", "statement_kinds": ["import"]}],
    "seed_manifest": {
        "base": [{"stable_id": "pkg.m|pkg.m.C|pkg.m.C.f|function|method|0", "qname": "pkg.m.C.f",
                  "span": {"file": "pkg/m.py", "start_line": 10, "end_line": 12}}],
        "arm": [],
    },
    "changed_artifacts": [{"path": "reproduce.py", "role": "reproduction_scenario",
                           "verification_status": "not_executed"}],
    "affected_symbols": [
        {"qname": "tests.test_m.test_f", "relation": "caller", "call_form": "named",
         "role": "test", "connected_to": "pkg.m.C.f"},
        {"qname": "pkg.m.top", "relation": "upstream_reachable", "min_distance": 2,
         "reached_through": "named_calls", "role": "production_source",
         "connected_to": "pkg.m.C.f"},
        {"qname": "pkg.m.caller", "relation": "caller", "call_form": "named",
         "role": "production_source", "connected_to": "pkg.m.C.f"},
    ],
    "downstream_dependencies": [{"qname": "pkg.m.helper", "relation": "callee",
                                 "connected_to": "pkg.m.C.f"}],
    "coverage": {
        "codeql_status": "available", "codeql_reason": "",
        "changed_lines": {"unmapped": 0}, "changed_files_structurally_analysed": 1,
        "direct_edit_sites": 2, "affected_by_role": {"production_source": 2, "test": 1},
        "affected_by_call_form": {"named": 2, "named_calls": 1},
        "downstream_by_role": {"production_source": 1}, "ignored_untracked_files": [],
        "gaps": [{"kind": "module_level_edit_not_seeded", "path": "pkg/m.py",
                  "statement_kinds": ["import"]}],
    },
}


def test_render_arm_shows_every_section_and_orders_affected():
    text = "\n".join(runlog.render_arm(PAYLOAD))
    for expected in ("codeql=available", "~ C.f", "pkg/m.py:3", "base  C.f 10-12",
                     "reproduce.py", "affected    3", "downstream  1",
                     "module_level_edit_not_seeded"):
        assert expected in text, expected
    order = [text.index(q) for q in ("pkg.m.caller", "pkg.m.top", "tests.test_m.test_f")]
    assert order == sorted(order)          # production callers, upstream, then tests


def test_run_saves_terminal_output_and_stage0_section(tmp_path, monkeypatch, capsys):
    static = tmp_path / "outputs" / "static" / "case"
    for arm in ("gold", "candidate"):
        (static / arm).mkdir(parents=True)
        (static / arm / "stage0_scope.json").write_text(json.dumps({**PAYLOAD, "arm": arm}))
    calls = []

    def fake_main(argv):
        calls.append(argv)
        print(f"== output of {argv[4]}")
        return 0

    import static_analysis.cli as static_cli
    monkeypatch.setattr(static_cli, "main", fake_main)
    path, status = runlog.run_instance(
        "case", work=tmp_path / "work", outputs=tmp_path / "outputs",
        log_root=tmp_path / "logs", limit=99,
    )
    text = path.read_text()
    assert status == 0
    assert [c[4] for c in calls] == ["extract", "relate", "diff"]
    assert ["--limit", "99"] == calls[2][-2:]
    for expected in ("== output of extract", "== output of diff", "stage 0 scope",
                     "candidate  codeql=available", "finished in"):
        assert expected in text
    assert (tmp_path / "logs" / "case" / "latest.log").read_text() == text
    assert "== output of relate" in capsys.readouterr().out     # still shown live


def test_failed_step_stops_and_is_logged(tmp_path, monkeypatch):
    import static_analysis.cli as static_cli

    def failing(argv):
        if argv[4] == "relate":
            raise SystemExit("codeql exploded")
        return 0

    monkeypatch.setattr(static_cli, "main", failing)
    path, status = runlog.run_instance("case", work=tmp_path, outputs=tmp_path,
                                       log_root=tmp_path / "logs")
    text = path.read_text()
    assert status == 1
    assert "codeql exploded" in text and "later steps skipped" in text
    assert "$ python -m static_analysis.cli diff" not in text


def test_logs_command_lists_and_prints(tmp_path, capsys):
    folder = tmp_path / "logs" / "case"
    folder.mkdir(parents=True)
    (folder / "20261002-100000.log").write_text("old run\n")
    (folder / "20261002-110000.log").write_text("new run\n")
    (folder / "latest.log").write_text("new run\n")
    base = ["--log-dir", str(tmp_path / "logs"), "logs", "case"]
    assert scope_cli.main(base) == 0
    assert capsys.readouterr().out == "new run\n"
    assert scope_cli.main([*base, "20261002-100000"]) == 0
    assert capsys.readouterr().out == "old run\n"
    assert scope_cli.main([*base, "--list"]) == 0
    assert capsys.readouterr().out.count(".log") == 2


def test_unknown_ids_are_refused_before_anything_runs(tmp_path, monkeypatch):
    import pytest
    import static_analysis.cli as static_cli
    work = tmp_path / "work"
    (work / "real__case-1").mkdir(parents=True)
    (work / "real__case-1" / "input_manifest.json").write_text("{}")
    monkeypatch.setattr(static_cli, "main", lambda argv: pytest.fail("must not run"))
    logs = tmp_path / "logs"
    with pytest.raises(SystemExit) as stop:
        scope_cli.main(["--work", str(work), "--log-dir", str(logs),
                        "run", "real__case-1", "#", "one", "or", "more"])
    assert "#" in str(stop.value) and "nothing was run" in str(stop.value)
    assert not logs.exists()


def test_interrupted_run_still_updates_latest(tmp_path, monkeypatch):
    import pytest
    import static_analysis.cli as static_cli

    def interrupt(argv):
        print("half way")
        raise KeyboardInterrupt

    monkeypatch.setattr(static_cli, "main", interrupt)
    with pytest.raises(KeyboardInterrupt):
        runlog.run_instance("case", work=tmp_path, outputs=tmp_path, log_root=tmp_path / "logs")
    latest = (tmp_path / "logs" / "case" / "latest.log").read_text()
    assert "half way" in latest and "interrupted" in latest
