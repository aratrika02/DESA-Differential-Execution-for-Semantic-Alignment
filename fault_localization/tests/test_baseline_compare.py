from fault_localization.baseline import extract_names, lookup
from fault_localization.codegraph import CodeGraph
from fault_localization.compare import drop_root_new_files
from fault_localization.tests.fixture_repo import build

ISSUE = '''Invoice.total adds tax twice
Calling `round_money` on totals is wrong; also helper() is odd.
Traceback (most recent call last):
  File "/usr/lib/site-packages/shop/billing/invoice.py", line 8, in total
the shop is closed. Discount works.'''


def test_extract_names():
    f = extract_names(ISSUE)
    assert ("/usr/lib/site-packages/shop/billing/invoice.py", "total") in f["traceback"]
    assert ("Invoice", "total") in f["dotted"]
    names = {n for (n,) in f["names"]}
    assert {"round_money", "helper", "Invoice", "total"} <= names
    assert "shop" not in names and "Discount" not in names     # plain words are not code-like


def test_lookup(tmp_path):
    kg = CodeGraph(str(build(tmp_path)))
    locs, log = lookup(extract_names(ISSUE), kg)
    assert locs[0]["method_name"] == "total" and locs[0]["score"] >= 3          # traceback frame ranks first
    uids = {(l["file_path"], l["class_name"], l["method_name"]) for l in locs}
    assert ("shop/billing/invoice.py", "Invoice", "total") in uids        # traceback + dotted
    assert ("shop/billing/legacy.py", "Invoice", "total") in uids         # name 'total' matches both
    assert ("shop/utils.py", "", "round_money") in uids
    assert ("shop/utils.py", "", "helper") in uids and ("shop/billing/legacy.py", "", "helper") in uids
    tb = [x for x in log if x["kind"] == "traceback"][0]
    assert tb["matches"] == 1


def test_drop_root_new_files():
    patch = ('diff --git a/reproduce.py b/reproduce.py\nnew file mode 100644\n--- /dev/null\n+++ b/reproduce.py\n'
             '@@ -0,0 +1 @@\n+print(1)\n'
             'diff --git a/pkg/new.py b/pkg/new.py\nnew file mode 100644\n--- /dev/null\n+++ b/pkg/new.py\n'
             '@@ -0,0 +1 @@\n+x = 1\n'
             'diff --git a/pkg/a.py b/pkg/a.py\n--- a/pkg/a.py\n+++ b/pkg/a.py\n@@ -1 +1 @@\n-a\n+b\n')
    out = drop_root_new_files(patch)
    assert "reproduce.py" not in out and "pkg/new.py" in out and "pkg/a.py" in out


def test_traceback_order_kept(tmp_path):
    kg = CodeGraph(str(build(tmp_path)))
    issue = ('  File "x/shop/utils.py", line 2, in round_money\n'
             '  File "x/shop/billing/invoice.py", line 8, in total\n')
    f = extract_names(issue)
    assert [fn for _, fn in f["traceback"]] == ["round_money", "total"]
    locs, _ = lookup(f, kg)
    assert locs[0]["method_name"] == "total"          # last frame (closest to the error) ranks first
