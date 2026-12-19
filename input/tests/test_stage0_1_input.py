"""Gates for Stage 0 (input) and Stage 1 (profile).

The Stage 0 gate that matters: the test patch must never enter an Instance.
The Stage 1 gate that matters: opaque extensions must also be fingerprinted.
"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from input.loader import (
    ArtifactMissing,
    dataset_cache_path,
    load_candidate_patch,
    load_instance,
    sanitise_row,
)
from input.models import FORBIDDEN_DATASET_FIELDS, Instance, Profile
from input.profile import PROFILE_DIR, detect_profile, is_skipped, iter_files, load_profile

RAW_ROW = {
    "instance_id": "django__django-14434",
    "repo": "django/django",
    "base_commit": "0be51d2226fce030ac9ca840535a524f41e9832c",
    "patch": "diff --git a/django/db/backends/base/schema.py b/x\n@@ -1 +1 @@\n-a\n+b\n",
    "problem_statement": "references_column is always false",
    # the answer -- must never survive
    "test_patch": "diff --git a/tests/schema/tests.py b/tests/schema/tests.py\n",
    "FAIL_TO_PASS": '["test_unique_constraint"]',
    "PASS_TO_PASS": '["test_other"]',
    "environment_setup_commit": "deadbeef",
}


# --------------------------------------------------------------------------
# Stage 0 -- THE FIREWALL
# --------------------------------------------------------------------------

def test_sanitise_row_drops_the_answer():
    clean = sanitise_row(RAW_ROW)
    for field in FORBIDDEN_DATASET_FIELDS:
        assert field not in clean, f"{field} survived sanitise_row"
    assert set(clean) == {"instance_id", "repo", "base_commit", "patch", "problem_statement"}


def test_instance_rejects_forbidden_fields():
    """extra='forbid' means a leak raises instead of passing silently."""
    with pytest.raises(ValidationError):
        Instance(
            instance_id="x", repo="a/b", base_commit="abc1234",
            gold_patch="diff --git a/x b/x\n", candidate_patch="diff --git a/x b/x\n",
            candidate_submission="s",
            test_patch="LEAKED",      # <- this must blow up
        )


def test_cached_dataset_never_contains_the_answer(tmp_path):
    """The firewall holds at the DISK boundary, not just in memory."""
    path = dataset_cache_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(sanitise_row(RAW_ROW)) + "\n", encoding="utf-8")
    text = path.read_text(encoding="utf-8")
    assert "test_patch" not in text
    assert "FAIL_TO_PASS" not in text


def test_load_instance_end_to_end(tmp_path):
    ds = dataset_cache_path(tmp_path)
    ds.parent.mkdir(parents=True)
    ds.write_text(json.dumps(sanitise_row(RAW_ROW)) + "\n", encoding="utf-8")

    patch_dir = tmp_path / "SUB" / "logs" / "django__django-14434"
    patch_dir.mkdir(parents=True)
    (patch_dir / "patch.diff").write_text("diff --git a/y b/y\n@@ -1 +1 @@\n-c\n+d\n")

    inst = load_instance("django__django-14434", "SUB", tmp_path)
    assert inst.repo == "django/django"
    assert inst.repo_slug == "django__django"
    assert "diff --git" in inst.candidate_patch
    assert not hasattr(inst, "test_patch")


def test_missing_candidate_patch_is_a_clear_error(tmp_path):
    with pytest.raises(ArtifactMissing) as err:
        load_candidate_patch("nope__nope-1", "SUB", tmp_path)
    assert "fetch_artifacts.sh" in str(err.value)   # tells you how to fix it


def test_bad_commit_is_rejected():
    with pytest.raises(ValidationError):
        Instance(instance_id="x", repo="a/b", base_commit="not-a-sha-at-all!",
                 gold_patch="diff --git a/x b/x\n", candidate_patch="diff --git a/x b/x\n",
                 candidate_submission="s")


# --------------------------------------------------------------------------
# Stage 1 -- PROFILES
# --------------------------------------------------------------------------

def test_opaque_extensions_must_be_fingerprinted():
    """The rule that stops silent 'patch didn't apply' failures."""
    with pytest.raises(ValidationError) as err:
        Profile(repo="a/b", package_roots=["b"],
                hash_extensions=[".py"], opaque_extensions=[".pyx"])
    assert "hash_extensions" in str(err.value)


def test_shipped_profiles_all_load():
    for path in sorted(PROFILE_DIR.glob("*.yaml")):
        profile = load_profile_from_file(path)
        assert profile.package_roots, f"{path.name}: no package roots"


def load_profile_from_file(path):
    import yaml
    return Profile(**yaml.safe_load(path.read_text(encoding="utf-8")))


def test_sklearn_profile_hashes_pyx_but_marks_it_opaque():
    """The exact case that distinguishes 'degraded' from 'absent' later."""
    profile = load_profile("scikit-learn/scikit-learn")
    assert ".pyx" in profile.opaque_extensions   # we cannot read it
    assert ".pyx" in profile.hash_extensions     # but we must notice it changed


def test_detect_profile_finds_package_and_cython(synthetic_repo):
    profile = detect_profile("test/mypkg", synthetic_repo)
    assert profile.package_roots == ["mypkg"]
    assert ".pyx" in profile.opaque_extensions
    assert ".pyx" in profile.hash_extensions
    assert "docs" in profile.skip_dirs


# --------------------------------------------------------------------------
# file walking -- determinism
# --------------------------------------------------------------------------

def test_iter_files_is_sorted_and_skips(synthetic_repo, synthetic_profile):
    files = iter_files(synthetic_repo, [".py", ".pyi", ".pyx"], synthetic_profile.skip_dirs)
    names = [f.relative_to(synthetic_repo).as_posix() for f in files]
    assert names == sorted(names), "walk order must not depend on the filesystem"
    assert not any(n.startswith("docs/") for n in names)
    assert "mypkg/core.pyi" in names


def test_is_skipped():
    assert is_skipped("docs/guide.py", ["docs"])
    assert is_skipped("a/.git/x.py", [])
    assert not is_skipped("mypkg/core.py", ["docs"])
