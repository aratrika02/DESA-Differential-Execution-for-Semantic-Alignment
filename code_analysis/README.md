# code_analysis: Stage 2 code analysis agent

Plan: "Implementation Plan: LLM-Driven Repository-Level Code Analysis Agent" (owner, 2026-12-11), with the
decisions taken since: no CodeQL; Benzi behind an allowlist; tracer in the Modal sandbox; Stage 1
(`fault_localization/`) gives the starting locations; spec checking is a separate, later plan.

Status (2026-12-11): built; 12 offline tests pass (local executor, scripted LLM, stand-in MCP server).
**Not yet run in Modal, not yet run with a real model, Benzi not yet tried.** Agent model not chosen.
Prompt `code-analysis-v1` is a draft (not locked).

## Pipeline
```
issue -> Exp 3 reproduction (report + scripts) -> Stage 1 localizer -> Stage 2 agent -> evidence.json
```
The agent gets: the issue, Exp 3's verified reproduction observations, the reproduction scripts (replayed
into /tmp/repro from the transcript), and Stage 1's `bug_locations` as hints (`--hints auto` reads
`fault_loc_eval/runs/<id>/localization.json`).

## Tools (one LLM tool-calling loop; the LLM picks)
| Group | Tools | Runs |
|---|---|---|
| Structural retrieval | `search_class`, `search_class_in_file`, `search_method`, `search_method_in_class`, `search_method_in_file`, `search_code`, `search_code_in_file`, `search_docs`, `get_code_around_line` (Exp 3) + **`get_source`, `get_symbol`, `get_file_tree`, `get_file_skeleton`, `get_enclosing_scope`** | sandbox, `sandbox_tools/acr_tool.py`, base Python |
| Call graph + data flow | Benzi allowlist: `get_callers`, `call_tree`, `trace_path`, `backflow`, `forwardflow`, `profile`, `get_hierarchy`, `get_definition`, `search_symbols`, `skim_source`, `external_calls` | Mac, `benzi.py` (MCP over stdio), against `work/<id>/base` |
| Runtime evidence | `trace_execution` (function / line / variable), `run_python`, `write_script`, `list_scripts` | sandbox, `sandbox_tools/tracer.py` under the instance's `testbed` Python |
| Evidence + stop | `add_evidence` (exact file lines, copied), `add_tool_evidence` (exact excerpt of a result, checked line by line), `finish` | |

- Every tool result is numbered `[C<n>]`; an identical repeated call returns a pointer to the first result.
- Budget: 25 investigation rounds, then 2 wrap-up turns (evidence + finish only).
- Benzi's execution and edit tools (`execute_from`, `execute_generated_testcase`, `check_last_execution`,
  `rollback_edit`, `upgrade_to_pro`) are never exposed. Benzi starts only if the local checkout's `.py`
  files match the sandbox's (sha256 per file), else it is off for that run, with the reason recorded.

## Tracer (`sandbox_tools/tracer.py`)
- Python 3.6+, standard library only; records repository code only (no stdlib, no site-packages, no `<frozen>`).
- `function`: calls (caller, depth, arguments), returns, exceptions -> dynamic call graph.
  `line`: executed lines of target functions/files. `variable`: plus watched values when they change.
- **Values are shown safely**: basic types and small containers in full; other objects as `<Type at 0x..>`
  without calling `repr` (repr of a QuerySet or lazy object runs code and would change the run).
- Caps: events (default 20,000), time (120 s), value length (200). Subprocesses are not followed.
- The agent sees a compact summary; the full JSONL is saved to `<out>/<id>/traces/<C-id>.jsonl`.
- Names: `file::Class.method` with Class = the class that **defines** the method (Python 3.11+:
  `co_qualname`; older: looked up in the class's own attributes along the MRO, no `getattr`). Bare
  name if not found. Caches are keyed by (code object, filename): code objects with the same
  contents compare equal across files (e.g. empty `__init__.py` files).
- Imports: in `function` mode, calls made while a repo module or class body runs are counted
  separately (`functions_called_during_imports`) and not written as events unless `--import-events`.
  The program's own `__main__` body is not an import.
- Exceptions: `RAISED (may be caught)` for each raise / pass-through; `UNCAUGHT (ended the program)`
  only for the one that ended the run. Exit code 0 on a normal finish.
- The agent's summary lists every exception raised in repo code (type, function:line, count, first
  message; 20 max), because reproduction scripts often catch errors themselves, so nothing is
  uncaught and the last-events tail may not reach the raise (seen on pydata__xarray-6461).
- `--snapshot` (2026-12-12): objects recorded by their STORED fields (instance dict / slots), read through
  Python's built-in access paths only, so no code of the object's class runs (no getattr / repr / str /
  __eq__ / __len__ / __iter__ / properties / pickling); lazy objects stay unevaluated. Output e.g.
  {"@type": "Columns", "@id": "Columns#3", "table": {...}, "columns": ["name"]}; the same object keeps its
  @id across the trace and is re-recorded at every event (state changes). Limits: --snapshot-depth (3),
  --snapshot-items (20); --snapshot-functions to restrict it. numpy: shape / dtype / small values only.
- Also 2026-12-12 (default mode too): type checks use the object's real type (`issubclass(type(v), ..)`),
  because isinstance() reads v.__class__, which Django's LazyObject / SimpleLazyObject / LazySettings turn
  into "load myself"; containers and scalars are read through the built-in classes' own methods, so a
  subclass's __repr__ / __iter__ / __len__ / items never run. Tested with trap objects
  (tests/test_snapshot.py: every hook counts its calls; all counts must stay 0).
- Fixed 2026-12-11 after the first Modal check on django__django-14434 (wrong class names, empty
  `__init__.py` files merged, list filled by import-time calls, caught exceptions looked like errors).

## Safety / leakage
- Sandbox: SWE-bench instance image, network blocked, git history cleaned and checked (Exp 3's
  `sandbox.py`; the agent does not start if any problem remains).
- Scripts go to `/tmp/sdsl_work`, traces to `/tmp/sdsl_trace`; nothing is written under `/testbed`
  (`run.json` records `git status` at the end).
- No gold patch, no SWE-bench test patch.
- The agent's own conclusions (`report_hidden.json`) are kept apart from `evidence.json`.

## Run (SDSL root, venv on, `OPENROUTER_API_KEY` set, Modal logged in)
```bash
python -m code_analysis.cli prompt --instance-id django__django-14434        # first prompt, no sandbox/LLM
python -m code_analysis.cli tool   --instance-id django__django-14434 \
    --name trace_execution --args '{"mode": "function", "script": "/tmp/repro/<script>.py"}'   # one tool, no LLM
python -m code_analysis.cli run    --instance-id django__django-14434 --model <openrouter id>
```
Outputs: `outputs/code_analysis/<id>/<YYYYMMDD-HHMMSS>/` (one folder per run; `<id>/latest.txt` names the newest) with `evidence.json`, `report_hidden.json`, `transcript.json`,
`tool_log.json`, `traces/`, `run.json` (settings, setup notes, Benzi status, tokens, cost, providers).

Benzi needs, on the Mac: `pip install benzi mcp`, `benzi-login`, then `benzi.enabled: true` in
`config/default.yaml` once the half-day test has confirmed the launch command and tool names.

## Not built yet (from the plan)
- NetworkX/Graphviz graphs of the investigation (Module 5).
- OrcaLoca `SearchAgent` switch for Stage 1.
- Spec writing from `evidence.json` and the spec checks (second plan).

## Loop changes after the first real run (2026-12-11, django__django-14434, DeepSeek V4.1 Flash)
First run: 25 rounds, 46 tool calls, $0.0245; good investigation, but `finish` never called, all 9 evidence
items recorded in the last 2 turns, no `add_tool_evidence` (its own run results were lost), Benzi and
`trace_execution` not used.
- Status note after every 5th round (`evidence_reminder_every`): results so far vs evidence recorded.
- Wrap-up 3 turns (was 2), then one final turn offering only `finish` with `tool_choice` forcing it
  (`forced_finish` in run.json; `no_finish` if it still does not call it).
- `get_source` reads reproduction / scratch scripts by full path; start > end and ranges past the end
  return errors (one returned an empty result before).
- Provider pinned to DeepSeek (`allow_fallbacks: false`); the first run went to InferenceNet (26) and Morph (1).
- Prompt code-analysis-v2: run the real code path; re-create logic only if the real path cannot run here.
  `add_tool_evidence` on a run_python / trace_execution result requires `exercises` = real_code |
  simulated_logic (+ `stands_in_for`, `why_not_real`). Prompted by run 2 (E25: remove_field's filter copied
  into a probe instead of calling remove_field).

## Evidence auditor (`auditor.py`, prompt `prompts/auditor.md`, evidence-auditor-v2 draft)
Job: find evidence the agent SAW but did not record (v1's claim check was dropped by the owner, 2026-12-11).
Prompt v4: notes are not coverage (v2 dropped hidden items as "covered by E.."); keep when in doubt; importance
high = the fix requirements would be wrong or incomplete without it. Adjacent test functions of one file and
diff hunks of one file (within one tool result) are grouped into one candidate.
Prompt v5: the judge picks a category per kept item (failing_path, other_implementation, caller_or_consumer,
regression_commit, runtime_result, expected_behavior, context); code sets importance = high unless context
(v4's own high/medium labels were inconsistent: high-only recall 11/16). Source chunks are 30 lines (was 60).
For now ALL kept additions go into evidence_audited.json (option A), each with category and importance.
Model: deepseek/deepseek-v4.1-flash-1017 (was openai/gpt-6-luna-pro).
Post-hoc on a finished run; model `openai/gpt-6-luna-pro` (config `auditor:`). Never sees the repo, the
agent's report or any patch.
1. Code cuts every tool result into candidates: source per function/class (numbered lines; the agent's
   /tmp scripts skipped), diff hunks (git show), program output paragraphs and stderr. Candidates already
   covered by recorded evidence (>= 80% of their lines) and duplicates are dropped (~100 per run).
2. The LLM decides keep / drop for every candidate, in batches (`auditor_batch_chars`); a second round
   re-asks for any candidate left without a decision.
3. Kept candidates become additions (A1, ...; `added_by: auditor`), excerpt = the candidate text, copied
   by code. Writes `audit.json` (every candidate with its decision) and `evidence_audited.json`.
   v1 outputs were kept as `audit_v1.json` / `evidence_audited_v1.json`.

  python -m code_analysis.auditor --instance-id django__django-12663

Hide-and-recover test (`auditor_eval.py`, cases in `eval/auditor_holdout.json`): hides hand-picked
evidence items (chosen offline with the gold / candidate patches) from 4 dev runs, runs the auditor, and
reports recall over the hidden items whose content is among the candidates, plus the natural miss
(12663 `Query.output_field`). Results in `outputs/code_analysis/auditor_eval/`.

  python -m code_analysis.auditor_eval
