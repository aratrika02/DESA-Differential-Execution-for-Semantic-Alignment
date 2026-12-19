import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stage_a"))

import score_evidence as se  # noqa: E402

H, E = ["H1", "H2"], ["E1", "E2"]


def ans(rows):
    return {"scores": [{"hypothesis_id": h, "evidence_id": e, "score": v, "justification": j}
                       for h, e, v, j in rows]}


def test_valid_matrix():
    errors, got = se.validate(ans([("H1", "E1", 2, "doc says so"), ("H1", "E2", 0, ""),
                                   ("H2", "E1", -2, "doc contradicts"), ("H2", "E2", 0, "")]), H, E)
    assert errors == [] and got[("H2", "E1")] == (-2, "doc contradicts")


def test_missing_duplicate_bad_scale_no_justification():
    errors, _ = se.validate(ans([("H1", "E1", 3, "x"), ("H1", "E1", 1, "x"), ("H1", "E2", 1, ""),
                                 ("H3", "E1", 0, "")]), H, E)
    text = " ".join(errors)
    assert "not in" in text and "without justification" in text and "unknown pair" in text and "missing" in text


def test_hidden_notes_and_priors():
    hyps = [{"id": "H1", "description": "keep x", "prior": 0.7, "preserved_behavior": ["a"]}]
    items = [{"evidence_id": "E1", "type": "source", "role": "specification", "file_path": "f.py",
              "start_line": 1, "end_line": 2, "content": "code", "relevance": "GLM SAYS INTENT"}]
    p = se.build_prompt("{ISSUE}|{HYPOTHESES}|{EVIDENCE}|{PAIRS}", "issue", hyps, items, False)
    assert "GLM SAYS INTENT" not in p and "0.7" not in p and "f.py lines 1-2" in p and p.endswith("|1")
    assert "GLM SAYS INTENT" in se.build_prompt("{EVIDENCE}", "i", hyps, items, True)


def test_batches_split_and_retry(tmp_path=None):
    hyps = [{"id": "H1", "description": "d"}]
    items = [{"evidence_id": f"E{i}", "type": "source", "role": "diagnostic", "file_path": "f.py",
              "start_line": 1, "end_line": 1, "content": "x" * 100} for i in range(1, 6)]
    tpl = "{ISSUE}{HYPOTHESES}{EVIDENCE}"
    batches = se.split_evidence(tpl, "", hyps, items, False, 400)
    assert len(batches) > 1 and sum(len(b) for b in batches) == 5
