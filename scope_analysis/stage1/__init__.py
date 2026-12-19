"""Stage 1: the scope the ISSUE requires, from the problem statement and the
unpatched base repository only.

Nothing in this package may read the gold patch, the candidate patch, either
patched tree, their outputs, test patches or test results.  `firewall.py`
enforces that at runtime.
"""
