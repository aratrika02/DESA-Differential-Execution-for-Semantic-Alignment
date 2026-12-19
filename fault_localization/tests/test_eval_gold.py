from fault_localization.eval_gold import changed_base_lines, gold_locations, score

BASE = '''import os

X = 1


class A:
    flag = True

    @property
    def p(self):
        return 1

    def m(self):
        def inner():
            return 2
        return inner()


def f():
    return 3
'''

PATCH = '''diff --git a/pkg/mod.py b/pkg/mod.py
--- a/pkg/mod.py
+++ b/pkg/mod.py
@@ -6,7 +6,7 @@ X = 1
 class A:
-    flag = True
+    flag = False
 
     @property
     def p(self):
@@ -14,7 +14,8 @@ class A:
     def m(self):
         def inner():
-            return 2
+            return 22
+        # comment
         return inner()
 
 
@@ -19,2 +20,3 @@ def f():
 def f():
+    x = 0
     return 3
diff --git a/pkg/new.py b/pkg/new.py
new file mode 100644
--- /dev/null
+++ b/pkg/new.py
@@ -0,0 +1,2 @@
+def g():
+    return 4
'''


def test_gold_locations(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "mod.py").write_text(BASE)
    lines = changed_base_lines(PATCH)
    assert lines["pkg/new.py"]["new_file"]
    assert 7 in lines["pkg/mod.py"]["lines"] and 16 in lines["pkg/mod.py"]["lines"]
    g = gold_locations(PATCH, tmp_path)
    assert g["files"] == ["pkg/mod.py", "pkg/new.py"]
    assert g["functions"] == ["pkg/mod.py::A::m", "pkg/mod.py::f"]   # nested inner -> m
    assert g["classes"] == ["pkg/mod.py::A"]                          # class attribute change


def test_score():
    gold = {"files": ["a.py"], "functions": ["a.py::A::m", "a.py::f"], "classes": [], "module_level_files": []}
    s = score(gold, [{"file_path": "a.py", "class_name": "A", "method_name": "m"},
                     {"file_path": "a.py", "class_name": "B", "method_name": ""},
                     {"file_path": "b.py", "class_name": "", "method_name": "g"}])
    assert s["file_match"] and s["func_match"] is False and s["func_hit"]
    assert s["func_precision"] == 0.5 and s["func_recall"] == 0.5
