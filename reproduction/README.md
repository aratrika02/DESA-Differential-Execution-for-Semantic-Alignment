# Reproducer agent (pipeline step 0, 2026-12-12)

Issue text -> code search -> ONE reproduction script -> checked by reruns on the buggy code.
Replaces Experiment 3's reproducer (GLM, shell + write_file, no search tools, 5 min) as the first step.

| Part | Choice (owner, 2026-12-12) |
|---|---|
| Sees | `problem_statement` only (no hints, gold patch, SWE-bench tests) |
| Model | `deepseek/deepseek-v4.1-flash-1017`, reasoning high, provider not pinned |
| Tools | Stage 2 search tools (AutoCodeRover APIs, get_source, get_symbol, file tree / skeleton, enclosing scope) + write_script, run_python, trace_execution, list_scripts + finish (reused from code_analysis/agent.py) |
| Script contract | Set up, run the issue's scenario, check the reported behaviour; last line `BUG_REPRODUCED` or `BUG_NOT_REPRODUCED`; catch only the reported exception, so set-up errors end with a traceback |
| Check | Script copied to /tmp/repro/reproduce.py; repository put back as at the start; 3 fresh runs (PYTHONHASHSEED=0, repo first on the import path). Pass = every run exits 0 and ends with `BUG_REPRODUCED` |
| Budget | 10 min (LLM + tools) / 25 tool turns; last turn finish-only |
| Failed check | If the agent said "reproduced": shown what the check saw, may fix and finish again, up to 2 more tries; each retry gets at least 3 tool turns even after the 25 are used (time limit still applies) |
| Finish rule | `finish` with "reproduced" is refused (with a message) until the script has been run since it was last written (except on the forced last turn) |
| Final status | reproduced / check_failed / not_reproduced / environment_failure / no_script / no_finish / llm_error |

    python -m reproduction.cli prompt --instance-id ID
    python -m reproduction.cli run --instance-id ID
    printf "%s\n" ID1 ID2 | xargs -n 1 -P 4 -I{} python -m reproduction.cli run --instance-id {}

Output: `repro_out/<id>/<run>/reproduction.json` (status, checks with every run's exit code / marker / output
tails, agent report, LLM totals), `reproduce.py` (the checked script), `transcript.json`, `tool_log.json`,
`traces/`; `repro_out/<id>/latest.txt` = newest run.

Not yet: fault localization, Stage 2, the tracer check and DESA still read Experiment 3's reproductions.
