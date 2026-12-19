"""Run a script under py-tracer (ExplainBench) inside the sandbox. Python 3.6+.
usage: python run_pytracer.py OUT.jsonl SCRIPT [args...]"""
import json
import os
import runpy
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
out, script = sys.argv[1], sys.argv[2]
t0 = time.time()
try:
    from tracer import ExecutionTracer
except BaseException as e:                      # e.g. jsonpickle internals missing on an old version
    print("\nPYTRACER_SUMMARY:" + json.dumps({"status": "import_error", "error": repr(e)[:3000]}))
    sys.exit(0)
sys.argv = [script] + sys.argv[3:]
sys.path.insert(0, os.path.dirname(os.path.abspath(script)))
allowed = None
if os.environ.get("DESA_ALLOWED"):                 # focused mode: only these functions (py-tracer names)
    with open(os.environ["DESA_ALLOWED"]) as fh:
        allowed = set(json.load(fh))
status, code, err = "completed", 0, None
try:
    with ExecutionTracer(output_file=out, allowed_functions=allowed):
        runpy.run_path(script, run_name="__main__")
except SystemExit as e:
    code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    status = "exited"
except BaseException as e:
    status, code, err = "exception", None, type(e).__name__ + ": " + str(e)[:1000]
sys.stdout.flush()
print("\nPYTRACER_SUMMARY:" + json.dumps({"status": status, "exit_code": code, "error": err,
                                         "focused": allowed is not None, "n_allowed": len(allowed or ()),
                                         "seconds": round(time.time() - t0, 2)}))
