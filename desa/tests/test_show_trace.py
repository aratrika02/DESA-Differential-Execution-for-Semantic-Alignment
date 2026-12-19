from desa.patches import line_map
from desa.show_trace import caller_label, noise

PATCH = "--- a/p.py\n+++ b/p.py\n@@ -1,2 +1,4 @@\n def f(x):\n+    if x is None:\n+        x = 1\n     return x\n"


def test_noise_ignores_time_and_sees_values():
    e1 = [{"ev": "call", "fn": "p.py::f", "line": 1, "t": 0.1, "args": {"x": "<A at 0x1f>"}}]
    e2 = [{"ev": "call", "fn": "p.py::f", "line": 1, "t": 0.9, "args": {"x": "<A at 0x2e>"}}]
    assert noise(e1, e2) == "identical"
    assert noise(e1, [dict(e1[0], args={"x": 2})]).startswith("same path, 1")
    assert noise(e1, []).startswith("PATH DIFFERS")


def test_caller_label():
    m = line_map(PATCH)
    assert caller_label(m, "p.py::g:4") == "p.py::g:2" and caller_label(m, "p.py::g:2") == "p.py::g:+2"
    assert caller_label({}, "q.py::h:9") == "q.py::h:9" and caller_label(m, None) is None
