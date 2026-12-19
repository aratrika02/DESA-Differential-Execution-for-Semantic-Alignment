"""Final drift assessment: one 0-1 semantic-drift score per instance.

Pure code, no model call. Reads the two finished gap scores:
  intent gap  I = outputs/intent_scoring/<id>/pair_scores.json   pair_disagreement
  scope gap   S = outputs/scope_scoring/<id>/scope_scores.json   scope_pair
and combines them with a weighted noisy-OR (score.py). See docs/drift_scoring_plan.md.
"""
