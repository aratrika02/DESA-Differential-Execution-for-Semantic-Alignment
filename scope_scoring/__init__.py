"""Scope analysis Stage 4 (scoring): a continuous scope-misalignment score per instance.

Reads only the Stage 3a scope summaries (outputs/scope/<id>/<arm>/scope_summary.json)
and, for unmasking and baselines, outputs/scope/<id>/scope_alignment.json. Does
not modify or re-run any scope_analysis stage. See docs/scope_scoring_plan.md.
"""
