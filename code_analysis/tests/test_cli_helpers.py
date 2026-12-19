import json

from code_analysis.cli import load_hints, script_writes


def test_script_writes(tmp_path):
    tr = {"messages": [{"role": "assistant", "tool_calls": [
        {"function": {"name": "write_file", "arguments": json.dumps({"path": "/tmp/repro/a.py", "content": "print(1)"})}},
        {"function": {"name": "write_file", "arguments": json.dumps({"path": "/testbed/x.py", "content": "no"})}},
        {"function": {"name": "run", "arguments": json.dumps({"command": "python /tmp/repro/a.py"})}}]}]}
    (tmp_path / "reproduction_transcript.json").write_text(json.dumps(tr))
    w = script_writes(tmp_path)
    assert w == [{"path": "/tmp/repro/a.py", "content": "print(1)"}]


def test_load_hints(tmp_path):
    p = tmp_path / "localization.json"
    p.write_text(json.dumps({"bug_locations": [{"file_path": "a.py", "class_name": "A", "method_name": "m", "note": "x"}]}))
    hints, src = load_hints({"paths": {"stage1_runs": "nowhere"}}, "id", str(p))
    assert hints == [{"file_path": "a.py", "class_name": "A", "method_name": "m"}] and src == str(p)
    assert load_hints({"paths": {"stage1_runs": "nowhere"}}, "id", "none") == ([], None)
