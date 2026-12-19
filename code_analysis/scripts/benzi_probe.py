"""Benzi check without Modal or an LLM: start benzi-mcp on a local checkout, list its tools
and their argument schemas, and optionally call one allowlisted tool.

  python -m code_analysis.scripts.benzi_probe --repo work/django__django-14434/base
  python -m code_analysis.scripts.benzi_probe --repo work/django__django-14434/base \
      --call get_callers --args '{"...": "..."}'
"""
import argparse, json, time
from pathlib import Path
import yaml
from code_analysis.benzi import BenziClient

ROOT = Path(__file__).resolve().parents[2]

ap = argparse.ArgumentParser()
ap.add_argument("--repo", required=True)
ap.add_argument("--call")
ap.add_argument("--args", default="{}")
ap.add_argument("--quiet", action="store_true", help="skip the tool schemas")
ap.add_argument("--allow", default="", help="comma list: extra read-only tools to allow for THIS probe only")
a = ap.parse_args()

cfg = yaml.safe_load((ROOT / "code_analysis/config/default.yaml").read_text())["benzi"]
repo = str((ROOT / a.repo).resolve())
cmd = [c.replace("{repo}", repo) for c in cfg["command"]]
cwd = (cfg.get("cwd") or "").replace("{repo}", repo) or None
print("command:", cmd, " cwd:", cwd)
allow = list(cfg["allowlist"]) + [x.strip() for x in a.allow.split(",") if x.strip()]
c = BenziClient(cmd, cwd, allow, cfg.get("timeout_seconds", 120))
t0 = time.time()
try:
    c.start()
    print(f"started + initialized in {time.time()-t0:.1f}s")
    print("\nserver offers (%d):" % len(c.server_tools), ", ".join(sorted(c.server_tools)))
    missing = sorted(set(allow) - set(c.server_tools))
    print("allowlisted but NOT offered:", missing or "none")
    if not a.quiet:
        print("\nallowlisted tools exposed to the agent, with argument schemas:")
    for n, t in ([] if a.quiet else sorted(c.tools.items())):
        print(f"\n== {n}\n{t['description'][:300]}\n{json.dumps(t['input_schema'], indent=1)}")
    if a.call:
        t1 = time.time()
        out = c.call(a.call, json.loads(a.args))
        print(f"\n== call {a.call} ({time.time()-t1:.1f}s, {len(out)} chars)\n{out[:6000]}")
finally:
    c.close()
