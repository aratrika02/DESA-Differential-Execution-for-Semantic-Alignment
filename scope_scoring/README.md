# scope_scoring — scope analysis Stage 4 (scoring)

Runs after Stage 3a. Only `judge` calls the model (GLM 5.3, 2 calls per instance
plus any repair/retry); `units`, `score`, `table` and D are model-free.

One 0–1 scope-misalignment score per instance, from the scope analyser's Stage 3a
summaries. Plan and decisions: `docs/scope_scoring_plan.md`.

| file | what |
|---|---|
| `units.py` | lists the units (requirements + every location/attribute/signature either patch changes) |
| `prompt.py` | J prompt (`scope-pair-v1`) |
| `judge.py` | J: both orders, checks, repair/retry, per-unit average |
| `deterministic.py` | D: fixed-rule scores for the same units (comparison) |
| `score.py` | `scope_pair` (main), D and Stage 3 baselines |
| `firewall.py` | judge reads only the two summaries |
| `cli.py` | commands below |

```
python -m scope_scoring.cli units  <id>...          # units + D scores, no model call
python -m scope_scoring.cli prompt <id>             # J prompt, no model call
python -m scope_scoring.cli judge  <id>...          # J (GLM 5.3, both orders)
python -m scope_scoring.cli show   <id>... --reasons
python -m scope_scoring.cli score  <id>...
python -m scope_scoring.cli table  <id>...          # outputs/scope_scoring/scope_scores.csv
```

Outputs: `outputs/scope_scoring/<id>/pair.json` (J answers),
`outputs/scope_scoring/<id>/scope_scores.json` (scores). Model cache:
`cache/scope_scoring/llm`.
