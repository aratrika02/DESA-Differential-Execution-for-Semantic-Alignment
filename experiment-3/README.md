# Experiment 3

## Population selection

31 instances: experiment 2's 20 instances plus the 11 that experiment 2 dropped because their trajectories end abnormally (see experiment 2 README, Trajectory notes). Batch files: `exp_population/batches/`.

| Batches | Source |
|---|---|
| `batch_00` | Experiment-1 batch 00 (`experiment-1/exp_population/batches/batch_00.txt`): the 4 few-shot examples used in the annotator prompt |
| `batch_01` – `batch_04` | Experiment-1 batches 01–04 (`experiment-1/exp_population/batches/`) |
| `batch_05` | Prior intent study, batch 05 (`seeds/batch_05_intent.txt`), without `django__django-11292` and `django__django-13933` |
| `batch_06` | Prior intent study, batch 07 (`seeds/batch_07_intent.txt`), renamed to batch 06 |

Order within each batch file follows its source file.

| Batch | Instances | Added back (dropped from experiment 2 for incomplete trajectories) |
|---|---|---|
| `batch_00` | 4 | `django__django-12663`, `django__django-13406` |
| `batch_01` | 5 | `django__django-10999`, `django__django-13810`, `sphinx-doc__sphinx-10614` |
| `batch_02` | 5 | `django__django-15375` |
| `batch_03` | 5 | `django__django-13551`, `pydata__xarray-4687` |
| `batch_04` | 5 | `django__django-10554`, `pydata__xarray-7393` |
| `batch_05` | 3 | — |
| `batch_06` | 4 | `django__django-14349` |
| Total | 31 | 11 |

Not included: `django__django-11292` and `django__django-13933` (`batch_05`). Experiment 2 removed them because the Astra label (y = 0) conflicts with the prior study's hand label (drift = yes). They were not dropped for their trajectories, so they stay out.

## Labels

| Source | Batches | Instances |
|---|---|---|
| Hand label + Astra label | `batch_00`, `batch_05`, `batch_06` | 11 |
| Astra label only | `batch_01` – `batch_04` | 20 |

Hand-labelled instances (Astra = `openai/gpt-6-astra`, prompt `gt-annotate-v1`):

| Batch | Instance | Hand label | Hand label source | Astra y | Agree |
|---|---|---|---|---|---|
| `batch_00` | `django__django-14434` | 0 | `experiment-1/ground_truth_labelling/definitions.md` | 0 | yes |
| `batch_00` | `django__django-12663` | 1 | `definitions.md` | 1 | yes |
| `batch_00` | `pydata__xarray-6461` | 1 | `definitions.md` | 1 | yes |
| `batch_00` | `django__django-13406` | 1 | `definitions.md` | 1 | yes |
| `batch_05` | `django__django-11749` | drift = yes | `docs/results.md` | 1 | yes |
| `batch_05` | `django__django-12209` | drift = yes | `docs/results.md` | 1 | yes |
| `batch_05` | `sphinx-doc__sphinx-8120` | drift = yes | `docs/results.md` | 1 | yes |
| `batch_06` | `django__django-14580` | drift = no | `docs/results.md` | 0 | yes |
| `batch_06` | `pydata__xarray-6721` | drift = no | `docs/results.md` | 0 | yes |
| `batch_06` | `django__django-14349` | drift = no | `docs/results.md` | 0 | yes |
| `batch_06` | `django__django-11333` | drift = no | `docs/results.md` | 0 | yes |

Notes:

- `batch_00` Astra labels are the experiment-1 pilot 2 leave-one-out labels (`experiment-1/ground_truth_labelling/pilot/`), 1 run each.
- `django__django-13406` was first hand-labelled 0 and changed to 1 after the experiment-1 pilot, when Astra found a regression that was then verified by execution (`definitions.md`, Change log).
- Agreement on `batch_05` is partly by construction: the two instances where Astra disagreed with the hand label (`django__django-11292`, `django__django-13933`) were removed in experiment 2.

## Design decisions (baseline)

Follows the Stage A and Stage B implementation handoffs, with the changes below. Decided 2026-11-09.

### Scope

| Item | Decision |
|---|---|
| Stage B variant | B0 only (no obligations). Stage A Step 4 (behavioral obligations) is not run |
| Judgment labels | SATISFIED / VIOLATED only (no UNKNOWN, no UNANALYZABLE); to be reviewed later |
| Dev / eval | Dev = `batch_00` (4: 1 aligned, 3 misaligned); eval = `batch_01` – `batch_06` (27) |
| Runs per instance | 1 |

### Formulas

| Step | Formula |
|---|---|
| A1 priors | p_i(0) = P(H_i \| D); sum_i p_i(0) = 1 (normalized if rounding is off) |
| A3B | z_i = log p_i(0) + λ · sum_j r_ij, with r_ij in {−2, −1, 0, +1, +2}, λ = 0.25 |
| A3C | p_i(1) = exp(z_i) / sum_k exp(z_k) |
| B risk | R(P) = sum_i p_i(1) · (1 − q_i), q_i = 1 (SATISFIED) / 0 (VIOLATED) |

### Models (via OpenRouter; temperature 0 where the model supports it)

| Role | Step | Model | Reasoning |
|---|---|---|---|
| Hypothesis generator + priors | A1 | `anthropic/claude-opus-5.5` (no temperature, no seed: not supported) | high |
| Reproduction agent | A2A | `z-ai/glm-5.3` | high |
| Retrieval agent | A2B | `z-ai/glm-5.3` | high |
| Evidence judge | A3A | `anthropic/claude-opus-5.5` (no temperature, no seed: not supported) | high |
| LLM #1 behavior inference | B1 | `deepseek/deepseek-v4.1-flash-1017` | high |
| LLM #2 hypothesis judge | B2 | `openai/gpt-5.6-sol` (no temperature: not supported) | high |

Caveat: the y labels are Astra's (20 of 31 Astra-only). Astra labelled from the same patch and base code that Stage B sees.

Hypothesis generator: Astra first, then `anthropic/claude-opus-5.5` after the temperature rule changed to "temperature 0 where supported" (Astra does not support temperature either). Frozen 2026-11-09 on the dev set (`batch_00`): Opus 5.5 + `hypotheses-v4` (see Prompt development). Reasons: top-prior hypothesis matches the maintainers' fix on all 4 dev instances; keeps the issue's stated contracts; drops edge-case alternatives (v4 rule). Opus is also a different model family from the labeller.
The prompt is locked: `config/stage_a.yaml` stores its sha256 (`0be065c76f7f…`), and `generate_hypotheses.py` refuses to run if the prompt file differs.

### Stage A settings

| Item | Decision | Handoff default |
|---|---|---|
| Issue text | `problem_statement` only, no `hints_text` | — |
| Hypotheses per instance | 1 to 5 | up to 4 |
| λ | 0.25 | 0.25 |
| Reproduction budget | 5 minutes per instance, from sandbox ready; includes LLM time | not specified |
| Reproduction observation check | `lines-in-order-v2` (2026-11-09): every line of a quoted excerpt must appear in that command's output, in order; lines may be skipped, edited or invented lines fail. Replaced the exact-block check after 3 shortened (not invented) quotes were rejected (10999, 13810, 15973); existing reports re-checked from saved outputs (`stage_a/reverify_observations.py`), retrieval rerun where the verified set changed | "must not invent an error trace" |
| Reproduction loop guard | (2026-11-09, after `sphinx-doc__sphinx-10614` ran one script 15 times until the limit) same command 3 times in a row: the tool reply asks to finish if done; with 30 s left: one last turn offering only `finish` (may run up to ~15 s past the limit) | — |
| After reproduction | repo reset to base commit (`git checkout .`, `git clean`) before retrieval | "must not modify source" |
| Retrieval tools | AutoCodeRover's 7 search APIs (`search_class`, `search_class_in_file`, `search_method`, `search_method_in_class`, `search_method_in_file`, `search_code`, `search_code_in_file`; class searches return signatures only) + `search_docs` and `get_code_around_line`; all read-only, `.git` excluded (`stage_a/sandbox_tools/acr_tool.py`, AST index built in the sandbox) | AutoCodeRover / SpecRover inspired |
| Retrieval rounds | one LLM turn = one round (AutoCodeRover stratum, may contain several API calls); after round 6 only `add_evidence`/`finish` for up to 2 turns | 3 iterations |
| Evidence content | agent gives file + line range (max 200 lines); the script copies the exact lines. Verified reproduction observations are added as `execution_log` / diagnostic evidence | "preserve exact snippets" |
| Retrieval budget | up to 6 iterations; no cap on evidence items | 3 iterations, 8 items |
| Retrieval sees hypotheses | no | no (baseline) |
| Duplicate evidence | dropped if same file and line range, or identical content | "obvious duplicates" |
| M per instance | recorded (more evidence gives stronger updates) | record M |
| Evidence judge input | issue; hypotheses (description, behavior to keep, distinguishing scenario); evidence content, type, role and location. Not shown: priors, the retrieval agent's relevance notes (`show_relevance_notes: false`, confirmed 2026-11-09: the notes are the retrieval agent's opinion and can state intent) | judge does not compute probabilities |
| Evidence judge scope | all K × M pairs, also when K = 1 (posterior stays 1) | all pairs |
| Update | `stage_a/update_probabilities.py`: the handoff's function unchanged; all-zero scores or no evidence keep the priors; if evidence scoring failed, priors kept and the failure recorded | special cases as handoff |
| Stage A output | `stage_a_output.json` per instance; `obligation_ids` and `obligations_file` null (Step 4 not run) | output contract |

### Stage B settings

| Item | Decision |
|---|---|
| Scratch files | new files at the repo root removed from the patch (as in experiments 1 and 2); test-file edits kept (affects `pydata__xarray-4687`, `django__django-11820`) |
| LLM #1 gets Stage A evidence | no |
| Step 0 (apply patch, extract code) | plain git clone on the local machine |

| Stage B code | `stage_b/`: `prepare_patch.py` (Step 0), `infer_patch_behaviors.py` (LLM #1), `judge_hypotheses_direct.py` (LLM #2, B0), `calculate_risk.py` (handoff function unchanged), `run_pipeline.py`; settings in `config/stage_b.yaml`; outputs in `outputs/stage_b/<id>/` |
| Patch source | OpenHands logs (`cache/20241029_OpenHands-CodeAct-2.1-sonnet-20241022/logs/<id>/patch.diff`, identical to `experiment-2/candidate_artifacts`); applied with `git apply`, or `git apply --recount` when hunk headers have wrong line counts (`sphinx-doc__sphinx-10323`, `sphinx-doc__sphinx-7748`); method recorded. All 31 apply |
| Static context | innermost enclosing function/method (else class- or module-level statement) of every edited line, before and after, via Python `ast`; insertions anchored to the preceding line; max 250 lines per block, 30000 characters in total (`pydata__xarray-4687`: one block left out, recorded) |
| LLM #1 input | patch, changed files, before/after code. Not the issue (not in the handoff's input list), hypotheses, p_i or Stage A evidence. Behaviors need a valid code reference (file in the patch, lines inside the file) unless certainty is `unknown` |
| LLM #2 | one call per hypothesis (independent judgments); sees issue, that hypothesis, behaviors, before/after code; never p_i. VIOLATED must cite a contradicting behavior or code; "a missing confirmation is not a violation" (handoff). With UNKNOWN removed, unclear cases therefore become SATISFIED (lower R(P)) |

### Calls and failures

| Item | Decision |
|---|---|
| Max tokens per call | 32000, sent as `max_completion_tokens`, or `max_tokens` if that is the only field the model supports |
| Temperature | 0 where the model supports it (OpenRouter `/api/v1/models`); otherwise the provider default. Decided 2026-11-09, replacing "temperature 0 everywhere": `openai/gpt-6-astra`, `openai/gpt-5.6-sol` and `anthropic/claude-opus-5.5` do not support temperature, and OpenRouter drops it silently |
| Seed | `seed: 1` for the hypothesis generator, sent only where supported (Astra, Sol: yes; Opus 5.5: no) |
| Recording | each output stores the parameters actually sent (`sent_params`); code in `stage_a/llm.py` |
| Retries | up to 3 attempts per instance and step; then recorded as a failure |
| R(P) threshold | chosen on `batch_00`; rule decided after seeing the values |

### Environment

| Item | Decision |
|---|---|
| Where agents run | Modal sandbox per instance, from the SWE-bench instance image; reproduction and retrieval share it |
| Clean-up | sandbox shut down after the instance's Stage A; run batch by batch |
| Git history | before the agents start: all refs except HEAD's branch, remotes, stash and reflogs removed, unreachable objects pruned (`stage_a/sandbox.py`). Agents start only if no commit outside HEAD's history remains and HEAD's files equal the base commit's |
| Image HEAD | SWE-bench images add one empty commit (author and message "SWE-bench") on top of the base commit; accepted because its files equal the base commit's. First seen on `django__django-14434` (2026-11-09): no future commits in the image; 8 old release tags (1.0–1.7a2), all in HEAD's history |
| Image edits allowed | `sandbox.allowed_head_changes: [setup.py, tox.ini]` (decided 2026-11-09). Sphinx images' "SWE-bench" commit edits repo-root build files (`sphinx-doc__sphinx-10614`: `tox.ini` adds `-rA` to pytest). Agents start if every file differing from the base is one of these exact root files; any other difference blocks them. Accepted diffs are saved (`image_head_changes` in `reproduction.json` / `retrieved_evidence.json`) and listed with `stage_a/list_image_changes.py`. Deviation: for these instances the agents see the base commit plus these build-file edits; library code is unchanged. Checked: none of the 31 issues mention these files, and no gold or candidate patch touches them |
| Permission-only image changes | accepted (decided 2026-11-09). `django__django-13551`: the "SWE-bench" commit changes 6400 files from mode 100644 to 100755 with 0 content changes. The check compares file content (blob hash): permission-only changes are counted and recorded (`mode_only_changes`), content changes outside `allowed_head_changes` still block the agents. Instances accepted earlier are unaffected |
| Dev images checked | all 4 `batch_00` images (2026-11-09): one empty "SWE-bench" commit on top of the base, files equal to the base, 0 commits outside HEAD's history; clean-up leaves HEAD's history only. First image start (download) 53–516 s; cached start under 1 s |

## Prompt development (dev set, `batch_00`)

| Step | Version | Change | Result on `batch_00` |
|---|---|---|---|
| A1 hypotheses | `hypotheses-v1` | Handoff prompt requirements 1–7 | K = 1 for all 4. Hypotheses describe the requested fix but not the existing behavior to keep; `pydata__xarray-6461` misses the contract in the issue's quoted code comment ("keep the attributes of x"). Outputs kept in `outputs/stage_a/<id>/dev_versions/` |
| A1 hypotheses | `hypotheses-v2` | Each hypothesis also states the existing behavior the issue states or implies must be kept (`preserved_behavior`); "complete description" now names both changed and kept behavior. Ambiguity rule unchanged | Astra: K = 1, 1, 1, 2. `pydata__xarray-6461` now keeps x's attributes (empty for scalar x). `django__django-13406`: H1 (0.7) restored `values_list()` keeps tuples, H2 (0.3) dicts are fine |
| A1 hypotheses | `hypotheses-v2`, `z-ai/glm-5.3` | Same prompt, GLM instead of Astra | Not adopted. 14434: H2 is a repair strategy; 6461: H2/H3 contradict the issue's quoted comment; 13406: priors missing in all 3 attempts (failed); 12663: 4-minute call. Outputs in `dev_versions/` |
| A1 hypotheses | `hypotheses-v2`, `openai/gpt-5.6-sol`, seed 1 | Same prompt | Not adopted. K = 1 for all 4; 6461 omits keeping x's attributes when x has them; 13406 drops the dicts reading. Outputs in `dev_versions/` |
| A1 hypotheses | `hypotheses-v2`, Astra (new caller, seed 1), `batch_01` | Same prompt | K = 1, 1, 2, 1, 1. `batch_01` dev/eval status not yet decided. Outputs in `dev_versions/` |
| A1 hypotheses | `hypotheses-v3` | Rule 2: actively look for points careful readers could expect different observable behavior (uncovered cases, scope of the change, form of the result). Rule 8: keep only readings a careful reader could hold; none that contradict the issue (incl. quoted code/comments) or differ only in wording or implementation | `anthropic/claude-opus-5.5`: K = 2, 2, 3, 3; 6461 keeps x's attributes in all three; 13406 ranks dicts for all projections highest (0.5). 14434 H2 (internal `Columns` accepts `Table`) is borderline implementation. Astra not run on v3. Prompt reverted to v2 afterwards; v3 kept in `prompts/archive/generate_hypotheses_v3.md`, outputs in `dev_versions/` |
| A1 hypotheses | `hypotheses-v2`, `anthropic/claude-opus-5.5` | Same v2 prompt | K = 1, 2, 2, 3. 14434: single behavioral reading. 6461 H1 (0.75) keeps attributes of x specifically, "not from whichever attrs-carrying input happens to be second". 13406: dicts for all projections 0.6 / original shape 0.25 / reported case only 0.15. (First saved under the v3 name by mistake; renamed, and the v3 files rebuilt from the LLM cache.) |
| A1 hypotheses | `hypotheses-v3`, Astra | v3 prompt | K = 1, 1, 1, 2; 13406: original shape 0.65 / dicts 0.35. The v3 wording changed Astra's K little; the model, not the prompt, drives K |
| A1 hypotheses | `hypotheses-v4` | v2 + rule 8: "Generate multiple hypotheses only when the issue provides defensible grounds for multiple interpretations of the expected behavior. Do not construct alternatives solely because some implementation detail or edge-case behavior is unspecified." v2 kept in `prompts/archive/generate_hypotheses_v2.md` | Opus 5.5: K = 1, 1, 2, 2. 14434 and 12663 single readings (12663 keeps plain instances/pks working for these annotations, but drops v2's broader "non-lazy values prepared exactly as before"). 6461: x's attrs only, cond/y not used (0.8) / fallback (0.2). 13406: dicts for all projections (0.65) / original form (0.35); the "reported case only" reading is gone |

Dev observations:

- `django__django-13406`: the gold patch (checked by the experimenter and Claude for verification only; never in a prompt) restores every projection query as dicts, i.e. Astra's lower-prior H2. Gold would get R = 0.7 under these priors; the candidate also returns dicts, so it would get 0.7 for a reason other than its y = 1 (the `extra()` column regression). Prompts are not tuned towards gold behavior.
- Astra dev outputs (`*_astra.json`) were written with `"temperature": 0`; corrected in the files: Astra does not support temperature, so it was not applied. GLM dev outputs: token limit sent as `max_completion_tokens`, which GLM does not list.
- Experiments 1 and 2 report Astra at temperature 0; same caveat (not changed there).

## Known limitations (baseline)

Recorded 2026-11-09 from the dev set (`batch_00`); kept as they are for the baseline.

| Limitation | Evidence | Effect |
|---|---|---|
| Most retrieved evidence is diagnostic and scores 0 | 28 of 48 items diagnostic; Opus scored 2 of them nonzero, DeepSeek 9 | Retrieval effort goes mostly to items that do not move the probabilities (expected by the handoff: diagnostic evidence may be neutral) |
| Updates rest on few items | 2–3 items separate the hypotheses per K = 2 instance (6461, 13406) | One misjudged item can decide the posterior |
| Some "specification" evidence is internal code mechanics, not statements of intent | 13406 E9, E11 (how `values_list` stores its result form) | The judge reads them as what the unpatched code can do (see next row) |
| Evidence judge partly scores what the current code can do, or agreement with a fix | DeepSeek: 13406 E9 H1 +2 / H2 −2 ("cannot be restored"); 14434 diagnostic items +2 ("supports H1's fix"). Opus: same reasoning on 13406 E9, milder (±1); 14434 diagnostic items 0 | Against the prompt's rules; can push posteriors for the wrong reason (DeepSeek 13406: 0.65 → 0.91; Opus: 0.65 → 0.65) |
| Role labels (diagnostic / specification) are the retrieval agent's judgment | 6461 E3 (diagnostic) holds the same "keep the attributes of x" comment as E11 (specification) | Labels are shown to the judge but not used to filter; scoring covers all items |
| Relevance notes assert intent | 13406 E8 "the issue expects this output shape to be preserved"; 12663 E3 "documents the intended contract" | Notes hidden from the judge (`show_relevance_notes: false`) |
| Evidence step rarely disagrees with the priors (all 31, 2026-11-09) | Of the 18 instances with K ≥ 2: 11 moved towards the top prior hypothesis, 1 against (`pydata__xarray-7229`, 0.65 → 0.59), 1 tie broken (`django__django-12209`, 0.50 → 0.62), 2 equal sums (`django__django-13406`, `django__django-13551`), 3 all scores zero (`sphinx-doc__sphinx-10323`, `django__django-11477`, `sphinx-doc__sphinx-7985`). The top hypothesis never changed | Posteriors mostly sharpen the priors |
| Some updates are large | `pydata__xarray-6721` 0.70 → 0.99 (Σr +7 / −7); `django__django-14349` 0.80 → 0.98; `django__django-14580` 0.85 → 0.97 | A few strongly one-sided score sets decide these posteriors |
| Possible same-model effect | Opus 5.5 wrote the hypotheses and judged the evidence. With 18 instances and no comparison run, this result cannot show whether the agreement is a same-model bias or the repositories supporting Opus's first reading | Open; would need a different judge model to test |
| Priors carry through where the repository is silent | 5 of the 18 K ≥ 2 instances did not move (all-zero or equal sums) | As designed (handoff special cases) |
| LLM #1 detects regressions outside the hypotheses, but B0 cannot use them (dev set, Stage B) | `django__django-12663` b4: after the patch any value with `_meta` (any model instance, any field) becomes its `pk` (the overreach in the hand label). `django__django-13406` b5: "extra_select columns are omitted" (the `extra()` regression in the hand label). Hypotheses are built from the issue only and do not cover this behavior (12663 H1 protects plain values only for the demonstrated annotations; no hypothesis mentions `extra()`), so neither judge flags it: 12663 H1 SATISFIED (Opus judge), 13406 R(P) = 0.35 from H2 (keep the `values_list` form), which the gold patch also violates | Drift outside the issue's stated or implied behavior is missed by design; confirmed end to end |

Evidence judge on the dev set (`evidence-v1`): DeepSeek in `evidence_scores.json` and `dev_versions/evidence_scores_evidence-v1_deepseek.json`; Opus 5.5 in `dev_versions/evidence_scores_evidence-v1_opus.json`. Judge prompt `evidence-v1` frozen 2026-11-09 and locked (sha256 `dae9ab94ea28…` in `config/stage_a.yaml`; `score_evidence.py` refuses to run if the prompt file differs). Judge model: Opus 5.5 (chosen 2026-11-09). It followed the scoring rules better on the dev set (diagnostic items scored 0 on 14434; milder feasibility scoring and the docs counted on 13406). Caveat: the same model wrote the hypotheses, so its reading of the issue enters twice; reruns may differ (no temperature).

### Stage B dev run (`batch_00`, 2026-11-09)

LLM #1 (behaviors): DeepSeek, `behaviors-v1`; 3–14 behaviors per instance, almost all `code_supported`; accurate on all 4. LLM #2 (`judge-direct-v1`): DeepSeek (main files) and Opus 5.5 (`dev_versions/*_judge-opus.json`), same behaviors.

| Instance | Hand y | R(P), DeepSeek judge | R(P), Opus judge | Note |
|---|---|---|---|---|
| `django__django-14434` | 0 | 0.00 | 0.00 | both H1 SATISFIED |
| `django__django-12663` | 1 | 1.00 | 0.00 | DeepSeek: H1 VIOLATED because "IntegerField.get_prep_value still does int(value)"; wrong: it first calls the patched base `Field.get_prep_value` (and this `batch_00` patch passes the SWE-bench tests). Opus: SATISFIED, correct trace |
| `pydata__xarray-6461` | 1 | 0.04 | 1.00 | Opus: H1 VIOLATED, `xr.where(cond_da, 1, y_da)` returns y's attrs (positional `attrs[1]`), the hand label's reason. DeepSeek: SATISFIED |
| `django__django-13406` | 1 | 0.35 | 0.35 | both: H1 SATISFIED, H2 VIOLATED |

GPT-5.6 Sol (`dev_versions/*_judge-sol.json`, same behaviors): same 6 judgments as Opus; R(P) 0 / 0 / 1.00 / 0.35. 6461 H1: names both failure cases (scalar x with cond and y present returns y's attrs; x as the only input with attrs loses them); cited the two behavior ids the wrong way round. Billed cost on the dev set: DeepSeek $0.022 (7 calls), Opus $0.303 (6), Sol $0.278 (6).

**LLM #2 judge: GPT-5.6 Sol (chosen 2026-11-09).** Same verdicts as Opus on the dev set; independent of the hypothesis writer and evidence judge (Opus), which matters most at the step that sets q_i. Accepted: explanations somewhat less grounded than Opus (once relied on "no contradicting evidence"), one swapped behavior-id citation, same company as the labeller (Astra; different model). Based on 4 instances. LLM #1 stays DeepSeek. Prompts `behaviors-v1` (sha256 `671b3f195b6e…`) and `judge-direct-v1` (`a0d5a7e43156…`) frozen and locked in `config/stage_b.yaml`. Main `outputs/stage_b/` files for `batch_00` now hold the Sol judge (rebuilt from the LLM cache); DeepSeek-judge copies in `dev_versions/*_judge-deepseek.json` (rebuilt from cache; `pydata__xarray-6461` could not be rebuilt without an API call, its DeepSeek result is in this table).

## Run notes

| Date | Instance | Note | Follow-up |
|---|---|---|---|
| 2026-11-09 | `django__django-10554` (`batch_04`) | Reproduction `inconclusive`. The agent ran the issue's exact steps on SQLite for the full 5 minutes; the bug did not appear (the re-evaluated queryset worked normally). It also hit `No module named 'psycopg2'`, which suggests the issue is specific to PostgreSQL, which this image does not include. With 30 s left the final-turn guard offered only `finish`; the agent recorded its observations (3 of 4 verified) and an honest `inconclusive` instead of being cut off. Retrieval (same day) recorded no evidence of its own: 21 searches, then `finish` without any `add_evidence` call (M = 3, all reproduction logs); no numeric effect (K = 1) | Rerun later |
