"""Reproduce: 1-element tuple rendered incorrectly by sphinx.pycode.ast.unparse."""
import sys

from sphinx.pycode import ast

CASES = [
    ("(1,)", "(1,)"),          # Tuple (single element)  <- reported bug
    ("(1, 2, 3)", "(1, 2, 3)"),
    ("()", "()"),
]

failures = []
for source, expected in CASES:
    module = ast.parse(source)
    actual = ast.unparse(module.body[0].value, source)
    print("source=%r expected=%r actual=%r" % (source, expected, actual))
    if actual != expected:
        failures.append((source, expected, actual))

if failures:
    for source, expected, actual in failures:
        print("MISMATCH: %r rendered as %r, expected %r" % (source, actual, expected))
    print("BUG_REPRODUCED")
else:
    print("BUG_NOT_REPRODUCED")
sys.stdout.flush()
