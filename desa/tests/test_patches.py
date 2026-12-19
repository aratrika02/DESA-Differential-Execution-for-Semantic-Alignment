from desa.patches import line_map, parse, to_base

PATCH = """diff --git a/pkg/core.py b/pkg/core.py
--- a/pkg/core.py
+++ b/pkg/core.py
@@ -1,4 +1,6 @@
 def get_value(x):
+    if x is None:
+        return 10
     return x
 
 
@@ -10,3 +12,2 @@ def other():
     a = 1
-    b = 2
     return a
diff --git a/pkg/new.py b/pkg/new.py
new file mode 100644
--- /dev/null
+++ b/pkg/new.py
@@ -0,0 +1,2 @@
+def f():
+    return 1
"""


def test_parse():
    p = parse(PATCH)
    assert p["pkg/core.py"]["new_changed"] == [2, 3] and p["pkg/core.py"]["old_changed"] == [11]
    assert p["pkg/core.py"]["old_anchor"] == [1]
    assert p["pkg/new.py"]["new_file"] and p["pkg/new.py"]["new_changed"] == [1, 2]


def test_line_map():
    m = line_map(PATCH)
    assert [to_base(m, "pkg/core.py", n) for n in (1, 2, 3, 4)] == [1, None, None, 2]
    assert to_base(m, "pkg/core.py", 7) == 5            # between hunks: shifted by 2
    assert to_base(m, "pkg/core.py", 12) == 10 and to_base(m, "pkg/core.py", 13) == 12   # line 11 deleted
    assert to_base(m, "pkg/core.py", 20) == 19          # after the last hunk: net +1 line
    assert to_base(m, "pkg/new.py", 1) is None and to_base(m, "pkg/other.py", 5) == 5
