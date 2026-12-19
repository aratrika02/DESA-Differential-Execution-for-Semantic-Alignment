"""Stage 3: scope alignment between the issue and each patch.

3A summarises each patch on its own against Stage 1's issue scope (placement
of every edit, coverage, state, contracts, gaps).  An LLM judge then compares
the two anonymous summaries and returns one of three verdicts:
both_aligned, gold_more_aligned, candidate_more_aligned.
A deterministic rule verdict is saved beside it for comparison.
"""
