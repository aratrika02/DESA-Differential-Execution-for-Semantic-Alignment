import sys
from pathlib import Path

HERE = Path(__file__).resolve()
for p in (HERE.parents[1] / "part_b", HERE.parents[2] / "experiment-3" / "stage_a", HERE.parents[2]):
    sys.path.insert(0, str(p))
import infer_patch_behaviors as ib  # noqa: E402

IDS = {"P1", "R1"}


def beh(**kw):
    b = {"id": "B1", "condition": "c", "effect": "e", "compared_to_before": "changed",
         "certainty": "code_supported", "evidence_ids": ["P1"]}
    b.update(kw)
    return b


def test_valid_and_checks():
    assert ib.validate({"behaviors": [beh()]}, IDS)[0] == []
    errs = ib.validate({"behaviors": [beh(certainty="observed"), beh(id="B1"), beh(id="X", evidence_ids=["P9"])]}, IDS)[0]
    assert any("needs a command run id" in e for e in errs)
    assert any("duplicate id" in e for e in errs) and any("bad id" in e for e in errs)
    assert any("unknown evidence ids" in e for e in errs)
    assert ib.validate({"behaviors": [beh(certainty="observed", evidence_ids=["R1"])]}, IDS)[0] == []


def test_runs_and_evidence_formatting_hide_notes():
    pairs = ib.run_pairs({"observation_pairs": [{"command_index": 6, "command": "python r.py",
                                                 "before": {"exit_code": 0, "stdout": "False\n", "stderr": ""},
                                                 "after": {"exit_code": 0, "stdout": "True\n", "stderr": ""},
                                                 "output_changed": True}]})
    assert pairs[0]["run_id"] == "R1"
    text = ib.format_runs(pairs, 100)
    assert "Original code" in text and "False" in text and "True" in text
    ev = [{"evidence_id": "P1", "type": "source", "role": "caller", "file_path": "a.py", "start_line": 1,
           "end_line": 2, "content": "x = 1", "relevance": "secret note"}]
    assert "secret note" not in ib.format_evidence(ev, False)
    p = ib.build_prompt("{PATCH}|{EVIDENCE}|{RUNS}", "DIFF", ev, pairs, {"show_relevance_notes": False,
                                                                       "max_output_chars_per_run": 100})
    assert p.startswith("DIFF|P1")
