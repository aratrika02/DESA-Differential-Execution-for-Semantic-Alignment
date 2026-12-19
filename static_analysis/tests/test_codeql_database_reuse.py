from pathlib import Path

from static_analysis.extractors.codeql import _database_complete


def _db(tmp_path: Path, yml: str, with_dataset: bool) -> Path:
    path = tmp_path / "db-x"
    path.mkdir()
    (path / "codeql-database.yml").write_text(yml)
    if with_dataset:
        (path / "db-python").mkdir()
    return path


def test_finished_database_is_reused(tmp_path):
    assert _database_complete(_db(tmp_path, "primaryLanguage: python\nfinalised: true\n", True))


def test_interrupted_build_is_not_reused(tmp_path):
    yml = "primaryLanguage: python\ninProgress:\n  primaryLanguage: python\nfinalised: false\n"
    assert not _database_complete(_db(tmp_path, yml, False))


def test_missing_dataset_is_not_reused(tmp_path):
    assert not _database_complete(_db(tmp_path, "finalised: true\n", False))


def test_missing_yml_is_not_reused(tmp_path):
    assert not _database_complete(tmp_path / "nothing")
