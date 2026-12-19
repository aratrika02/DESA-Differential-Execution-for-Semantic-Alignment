"""CPU replay of every number in the project report, from the stored experiment outputs in this repository.

No LLM call, no sandbox, no network. Each module recomputes one part of the report from per-instance files
(grades, hypotheses, test runs, verdicts) and, where the research code saved its own summary, checks that the
recomputation equals that summary. `src.replay.report` runs all of them and compares the results with the numbers
printed in the report (config/report_expected.yaml).
"""
