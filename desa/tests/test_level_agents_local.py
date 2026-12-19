"""Offline tests of desa/level_agents.py (no sandbox, no LLM)."""
import json
import subprocess
import sys

import pytest

from desa.generate import ROOT, load_cfg, load_instance
from desa.level_agents import SOURCE_SCRIPT, LevelInvestigator, judge_messages, regression_text


def test_source_script(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "m.py").write_text("class C:\n    @staticmethod\n    def f(x):\n        return x\n\ndef g():\n    pass\n")
    script = tmp_path / "s.py"
    script.write_text(SOURCE_SCRIPT)
    names = ["pkg/m.py::C.f", "pkg/m.py::g", "pkg/m.py::new_fn"]
    out = subprocess.run([sys.executable, str(script), str(tmp_path), json.dumps(names)], capture_output=True, text=True).stdout
    src = json.loads(out.split("SOURCES:", 1)[1])
    assert "@staticmethod" in src["pkg/m.py::C.f"] and "return x" in src["pkg/m.py::C.f"]
    assert "def g" in src["pkg/m.py::g"] and "added by the patch" in src["pkg/m.py::new_fn"]


IID = "django__django-14434"
need = pytest.mark.skipif(not (ROOT / "desa_out" / "phase2" / IID / "latest.txt").exists(), reason="no phase-2 output")


@need
@pytest.mark.parametrize("level", ["patch_analysis", "scope"])
def test_first_message_gold_free(level, monkeypatch):
    import desa.runner as R
    monkeypatch.setattr(R, "ROOT", ROOT)                 # test_desa_local points it at "/" and does not reset it
    cfg = load_cfg()
    li = LevelInvestigator(cfg, IID, load_instance(cfg, IID), client=None, level=level)
    msgs = li.first_messages({}, [], tool_groups="(tools)")
    text = msgs[1]["content"]
    assert "{" + "ISSUE}" not in text and "{" + "PATCH}" not in text
    low = text.lower()
    assert "gold" not in low and "on_fix" not in low and "must_not_break" not in low
    assert li.inputs["changed"] and all("::" in f for f in li.inputs["changed"])
    if level == "scope":
        assert "Not run" in text            # 14434 does not trigger the regression checker
    if level == "patch_analysis":           # patch-only: no issue, no definitions, no Stage 2 issue analysis
        issue = load_instance(cfg, IID)["problem_statement"]
        assert issue[:80] not in text and "DEFINITIONS" not in text and "misalign" not in low
    else:
        jm, _, _ = judge_messages(li, "ANALYSIS-TEXT")
        jt = jm[1]["content"]
        assert "ANALYSIS-TEXT" in jt and "{" + "ANALYSIS}" not in jt and "gold" not in jt.lower()


def test_regression_text_not_run():
    assert regression_text(load_cfg(), "no__such-1").startswith("Not run")
