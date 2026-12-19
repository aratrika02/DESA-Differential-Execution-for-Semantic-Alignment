import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
for p in (HERE.parents[1] / "part_b", HERE.parents[2] / "experiment-3" / "stage_a", HERE.parents[2]):
    sys.path.insert(0, str(p))
import rerun_reproduction as rr  # noqa: E402


def call(name, args):
    return {"id": "x", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def test_actions_in_order_and_scratch_only():
    t = {"messages": [
        {"role": "system", "content": "s"},
        {"role": "assistant", "content": "", "tool_calls": [call("write_file", {"path": "/tmp/repro/r.py", "content": "print(1)"}),
                                                            call("run", {"command": "python /tmp/repro/r.py"})]},
        {"role": "tool", "content": "ok"},
        {"role": "assistant", "content": "", "tool_calls": [call("write_file", {"path": "/testbed/x.py", "content": "bad"}),
                                                            call("run", {"command": "ls"}), call("finish", {"status": "reproduced"})]}]}
    a = rr.actions_from_transcript(t)
    assert [x["kind"] for x in a] == ["write_file", "run", "run"]
    assert a[0]["path"] == "/tmp/repro/r.py" and a[2]["command"] == "ls"


def test_norm_ignores_addresses_and_spaces():
    assert rr.norm("<obj at 0x7f00ab>  done\n") == rr.norm("<obj at 0x1234> done")
    assert rr.norm("False") != rr.norm("True")
