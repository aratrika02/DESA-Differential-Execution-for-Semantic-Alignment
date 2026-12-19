from __future__ import annotations

from pathlib import Path

from intent.pack import _source_diff, decorator_source


def record(source, decorators=()):
    return {"source": source, "decorators": list(decorators)}


def test_moved_decorator_appears_in_both_diffs():
    """11333: @lru_cache moves from get_resolver to a new helper."""
    old = record("def get_resolver(urlconf=None):\n    return build(urlconf)",
                 ["functools.lru_cache(maxsize=None)"])
    new = record("def get_resolver(urlconf=None):\n    return _cached(urlconf)")
    diff = _source_diff([old], [new],
                        [["@functools.lru_cache(maxsize=None)"]], [[]])
    assert "-@functools.lru_cache(maxsize=None)" in diff

    added = record("def _cached(urlconf=None):\n    return build(urlconf)",
                   ["functools.lru_cache(maxsize=None)"])
    diff = _source_diff([], [added], [], [["@functools.lru_cache(maxsize=None)"]])
    assert "+@functools.lru_cache(maxsize=None)" in diff


def test_unchanged_decorators_leave_diff_byte_identical():
    old = record("def value(self):\n    return 1", ["property"])
    new = record("def value(self):\n    return 2", ["property"])
    with_lines = _source_diff([old], [new], [["@property"]], [["@property"]])
    without = _source_diff([old], [new])
    assert with_lines == without
    assert "@property" not in with_lines


def test_added_symbol_without_decorators_is_unchanged():
    new = record("def helper():\n    return 1")
    assert _source_diff([], [new], [], [[]]) == _source_diff([], [new])


def test_decorator_source_reads_lines_above_span(tmp_path: Path):
    (tmp_path / "m.py").write_text(
        "import functools\n\n@functools.lru_cache(maxsize=None, typed=False)\n"
        "@other\ndef f():\n    return 1\n")
    span = {"file": "m.py", "start_line": 5, "end_line": 6}
    assert decorator_source(tmp_path, span) == [
        "@functools.lru_cache(maxsize=None, typed=False)", "@other"]


def test_decorator_source_falls_back_to_recorded_names(tmp_path: Path):
    (tmp_path / "m.py").write_text("def f():\n    return 1\n")
    span = {"file": "m.py", "start_line": 1, "end_line": 2}
    assert decorator_source(tmp_path, span, "property") == ["@property"]
