"""Gates for Stage 2 -- the three arms.

These are the tests that stop the fake-drift failure mode: an arm silently
pointing at the wrong tree, producing a perfect but fabricated drift signal.
"""

from __future__ import annotations

import shutil

import pytest

from input import git_ops
from input.checkout import ArmVerificationError, prepare_arms, verify_arms
from input.hashing import analysis_source_hash, diff_trees
from input.models import Instance, Profile
from input.tests.conftest import PATCH_COMMENT_ONLY, PATCH_PY, PATCH_PYI_ONLY, git


def make_instance(commit, gold=PATCH_PY, candidate=PATCH_COMMENT_ONLY) -> Instance:
    return Instance(
        instance_id="test__mypkg-1",
        repo="test/mypkg",
        base_commit=commit,
        gold_patch=gold,
        candidate_patch=candidate,
        candidate_submission="SUB",
    )


@pytest.fixture
def arms(monkeypatch, tmp_path, synthetic_repo, synthetic_commit, synthetic_profile):
    """Build three arms from the synthetic repo (no network)."""
    monkeypatch.setattr("input.checkout.GITHUB", str(synthetic_repo))
    inst = make_instance(synthetic_commit)
    return prepare_arms(inst, synthetic_profile,
                        cache_dir=tmp_path / "cache", workdir=tmp_path / "work")


# --------------------------------------------------------------------------
# fingerprint determinism
# --------------------------------------------------------------------------

def test_same_tree_same_fingerprint(synthetic_repo, synthetic_profile, tmp_path):
    copy = tmp_path / "elsewhere" / "deeply" / "nested"
    shutil.copytree(synthetic_repo, copy)
    a, _ = analysis_source_hash(synthetic_repo, synthetic_profile)
    b, _ = analysis_source_hash(copy, synthetic_profile)
    assert a == b, "fingerprint must not depend on where the tree sits on disk"


def test_fingerprint_notices_a_one_byte_change(synthetic_repo, synthetic_profile):
    before, _ = analysis_source_hash(synthetic_repo, synthetic_profile)
    path = synthetic_repo / "mypkg" / "core.py"
    path.write_text(path.read_text() + "\n")
    after, _ = analysis_source_hash(synthetic_repo, synthetic_profile)
    assert before != after


def test_fingerprint_ignores_skipped_dirs(synthetic_repo, synthetic_profile):
    before, _ = analysis_source_hash(synthetic_repo, synthetic_profile)
    (synthetic_repo / "docs" / "guide.py").write_text("# changed\n")
    after, _ = analysis_source_hash(synthetic_repo, synthetic_profile)
    assert before == after


# --------------------------------------------------------------------------
# THE .pyi CASE -- the bug this whole design exists to prevent
# --------------------------------------------------------------------------

def test_pyi_only_patch_changes_the_fingerprint(monkeypatch, tmp_path, synthetic_repo,
                                                synthetic_commit, synthetic_profile):
    """A patch touching only a stub file must still be detected."""
    monkeypatch.setattr("input.checkout.GITHUB", str(synthetic_repo))
    inst = make_instance(synthetic_commit, gold=PATCH_PYI_ONLY, candidate=PATCH_PY)
    result = prepare_arms(inst, synthetic_profile,
                          cache_dir=tmp_path / "cache", workdir=tmp_path / "work")
    assert result.base.source_hash != result.gold.source_hash


def test_pyi_only_patch_is_INVISIBLE_when_hash_extensions_is_too_narrow(
    monkeypatch, tmp_path, synthetic_repo, synthetic_commit
):
    """Proves the failure this guard prevents, so you can see it for yourself.

    With .pyi missing from hash_extensions the fingerprints match, the layer
    concludes the patch never applied -- and check 4 in verify_arms is what
    catches it and says why.
    """
    narrow = Profile(repo="test/mypkg", package_roots=["mypkg"],
                     hash_extensions=[".py"], opaque_extensions=[], skip_dirs=["docs"])
    monkeypatch.setattr("input.checkout.GITHUB", str(synthetic_repo))
    inst = make_instance(synthetic_commit, gold=PATCH_PYI_ONLY, candidate=PATCH_PY)

    with pytest.raises(ArmVerificationError) as err:
        prepare_arms(inst, narrow, cache_dir=tmp_path / "cache", workdir=tmp_path / "work")
    message = str(err.value)
    assert "identical fingerprints" in message or "hash_extensions" in message


# --------------------------------------------------------------------------
# arm construction and verification
# --------------------------------------------------------------------------

def test_three_arms_have_three_distinct_fingerprints(arms):
    hashes = {a.source_hash for a in arms.as_dict().values()}
    assert len(hashes) == 3


def test_each_arm_is_on_the_base_commit(arms, synthetic_commit):
    for arm in arms.as_dict().values():
        assert git_ops.head_commit(arm.path) == synthetic_commit


def test_patches_changed_the_files_they_named(arms):
    assert arms.gold.files_changed == ("mypkg/core.py",)
    assert arms.candidate.files_changed == ("mypkg/core.py",)
    assert arms.base.files_changed == ()


def test_patch_sha_recorded(arms):
    assert arms.gold.patch_sha256 and arms.candidate.patch_sha256
    assert arms.gold.patch_sha256 != arms.candidate.patch_sha256
    assert arms.base.patch_sha256 is None


def test_verification_catches_an_arm_pointing_at_base(arms):
    """The fake-drift failure mode, caught."""
    broken = arms
    object.__setattr__(broken, "candidate", broken.candidate.model_copy(
        update={"source_hash": broken.base.source_hash}
    ))
    with pytest.raises(ArmVerificationError) as err:
        verify_arms(broken)
    assert "identical fingerprints" in str(err.value)


def test_verification_catches_a_patch_touching_an_unexpected_file(
    monkeypatch, tmp_path, synthetic_repo, synthetic_commit, synthetic_profile
):
    """A patch that lands somewhere other than where it claims."""
    monkeypatch.setattr("input.checkout.GITHUB", str(synthetic_repo))
    inst = make_instance(synthetic_commit)
    result = prepare_arms(inst, synthetic_profile,
                          cache_dir=tmp_path / "cache", workdir=tmp_path / "work")

    # simulate a stray edit inside the candidate arm
    (result.candidate.path / "mypkg" / "__init__.py").write_text("# stray\n")
    object.__setattr__(result, "candidate", result.candidate.model_copy(
        update={"files_changed": git_ops.changed_files(result.candidate.path)}
    ))
    with pytest.raises(ArmVerificationError) as err:
        verify_arms(result)
    assert "patch/reality mismatch" in str(err.value)


def test_files_in_patch_parses_the_diff():
    assert git_ops.files_in_patch(PATCH_PY) == ("mypkg/core.py",)
    assert git_ops.files_in_patch(PATCH_PYI_ONLY) == ("mypkg/core.pyi",)


def test_diff_trees_explains_a_mismatch(arms, synthetic_profile):
    """When a check fails you need to see WHICH file differs."""
    report = diff_trees(arms.base.path, arms.gold.path, synthetic_profile)
    assert report["content_differs"] == ["mypkg/core.py"]


# --------------------------------------------------------------------------
# REGRESSION: relative paths must not resolve against the bare repo
# --------------------------------------------------------------------------

def test_relative_workdir_creates_arms_where_you_asked(
    monkeypatch, tmp_path, synthetic_repo, synthetic_commit, synthetic_profile
):
    """The bug seen on the first real run.

    `git worktree add` runs with cwd=<bare repo>.  A relative target path was
    therefore created INSIDE the bare repo, not in ./work.  Base then
    fingerprinted a directory that did not exist -- which returns the hash of
    nothing and looks like a perfectly valid arm.

    Here we deliberately pass relative paths from a different cwd.
    """
    monkeypatch.setattr("input.checkout.GITHUB", str(synthetic_repo))
    monkeypatch.chdir(tmp_path)

    inst = make_instance(synthetic_commit)
    result = prepare_arms(inst, synthetic_profile, cache_dir="cache", workdir="work")

    for name, arm in result.as_dict().items():
        assert arm.path.is_absolute(), f"{name}: path should be absolute"
        assert arm.path.is_dir(), f"{name}: worktree missing at {arm.path}"
        assert arm.file_count > 0, f"{name}: fingerprinted zero files"
        # and crucially: NOT inside the bare clone
        assert ".git/work" not in str(arm.path)
        assert str(arm.path).startswith(str(tmp_path / "work"))


def test_zero_file_arm_is_rejected(arms, synthetic_profile):
    """An arm with no files is never valid -- it must not pass verification."""
    object.__setattr__(arms, "base", arms.base.model_copy(update={"file_count": 0}))
    with pytest.raises(ArmVerificationError) as err:
        verify_arms(arms)
    assert "0 files" in str(err.value)


def test_fingerprint_covers_the_whole_repo_not_just_package_roots(
    synthetic_repo, synthetic_profile
):
    """Documents the design: hashing walks the whole tree.

    `package_roots` narrows what the ANALYSERS read later.  It must not narrow
    the fingerprint, because a patch can land anywhere and we need to notice.
    """
    from input.hashing import tree_entries
    names = [rel for rel, _ in tree_entries(synthetic_repo, synthetic_profile)]
    assert "setup.py" in names          # outside package_roots, still hashed
    assert "mypkg/fast.pyx" in names    # opaque, still hashed
    assert not any(n.startswith("docs/") for n in names)   # skip_dirs applied


def test_arm_with_nothing_to_hash_is_rejected(
    monkeypatch, tmp_path, synthetic_repo, synthetic_commit
):
    """A profile that excludes everything must fail loudly, not silently.

    Fingerprinting an empty set returns a valid-looking hash. Check 0 is what
    stops that from passing as three healthy arms.
    """
    monkeypatch.setattr("input.checkout.GITHUB", str(synthetic_repo))
    excludes_everything = Profile(
        repo="test/mypkg", package_roots=["mypkg"],
        hash_extensions=[".rs"],        # no Rust in this repo
        skip_dirs=["docs"],
    )
    inst = make_instance(synthetic_commit)
    with pytest.raises(ArmVerificationError) as err:
        prepare_arms(inst, excludes_everything,
                     cache_dir=tmp_path / "c", workdir=tmp_path / "w")
    assert "0 files" in str(err.value)


# --------------------------------------------------------------------------
# OS artefacts must not look like code changes
# --------------------------------------------------------------------------

def test_ds_store_is_not_a_code_change(arms):
    """macOS Finder writes .DS_Store into any folder you browse.

    Without filtering, simply looking at the worktree in Finder makes check 3
    fail with "changed but not named in patch: ['django/.DS_Store']".
    """
    (arms.candidate.path / "mypkg" / ".DS_Store").write_bytes(b"\x00finder")
    assert ".DS_Store" not in " ".join(git_ops.changed_files(arms.candidate.path))
    assert git_ops.changed_files(arms.candidate.path) == ("mypkg/core.py",)


def test_junk_detection():
    assert git_ops.is_junk("django/.DS_Store")
    assert git_ops.is_junk("a/__pycache__/x.cpython-312.pyc")
    assert git_ops.is_junk("mypkg/core.py.orig")
    assert not git_ops.is_junk("django/db/models/query.py")
    assert not git_ops.is_junk("mypkg/core.pyi")


def test_clean_junk_removes_and_reports(arms):
    (arms.base.path / ".DS_Store").write_bytes(b"x")
    (arms.base.path / "mypkg" / ".DS_Store").write_bytes(b"x")
    removed = git_ops.clean_junk(arms.base.path)
    assert removed == (".DS_Store", "mypkg/.DS_Store")
    assert not (arms.base.path / ".DS_Store").exists()


def test_verification_passes_with_finder_junk_present(arms):
    """The end-to-end version of the bug you hit."""
    (arms.candidate.path / "mypkg" / ".DS_Store").write_bytes(b"x")
    object.__setattr__(arms, "candidate", arms.candidate.model_copy(
        update={"files_changed": git_ops.changed_files(arms.candidate.path)}
    ))
    verify_arms(arms)   # must not raise


# --------------------------------------------------------------------------
# REGRESSION: stale worktree registrations
# --------------------------------------------------------------------------

def test_rebuild_after_folder_deleted_by_hand(
    monkeypatch, tmp_path, synthetic_repo, synthetic_commit, synthetic_profile
):
    """Git's worktree registry lives in the bare repo, not on disk.

    Deleting the folders with rm -rf (or rmtree) leaves stale registrations,
    and the next `worktree add` fails with "missing but already registered
    worktree". add_worktree must prune unconditionally.
    """
    import shutil
    monkeypatch.setattr("input.checkout.GITHUB", str(synthetic_repo))
    inst = make_instance(synthetic_commit)
    cache, work = tmp_path / "cache", tmp_path / "work"

    first = prepare_arms(inst, synthetic_profile, cache_dir=cache, workdir=work)
    shutil.rmtree(work / inst.instance_id)          # simulate `rm -rf work`

    second = prepare_arms(inst, synthetic_profile, cache_dir=cache, workdir=work)
    assert second.base.source_hash == first.base.source_hash


def test_force_rebuild_works_twice(
    monkeypatch, tmp_path, synthetic_repo, synthetic_commit, synthetic_profile
):
    """--force must be repeatable, not a one-shot."""
    monkeypatch.setattr("input.checkout.GITHUB", str(synthetic_repo))
    inst = make_instance(synthetic_commit)
    cache, work = tmp_path / "cache", tmp_path / "work"

    prepare_arms(inst, synthetic_profile, cache_dir=cache, workdir=work)
    prepare_arms(inst, synthetic_profile, cache_dir=cache, workdir=work, force=True)
    result = prepare_arms(inst, synthetic_profile, cache_dir=cache, workdir=work, force=True)
    assert len({a.source_hash for a in result.as_dict().values()}) == 3