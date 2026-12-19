"""Stage 2 -- the three arms.

Builds three copies of the repository:

    base       the repo at base_commit, untouched
    gold       base + the human's real fix
    candidate  base + the model's fix

WHY WE BUILD ALL THREE OURSELVES
--------------------------------
The known bug in the current Stage 3 is that it never verifies its --repo
argument is actually the patched checkout.  A wrong path gives silently wrong
evidence with every health signal green.

With three arms that stops being cosmetic.  If the candidate arm accidentally
points at base, every fact will say "candidate removed everything gold added"
-- a perfect, completely fabricated drift signal, with nothing to warn you.

So this module refuses to accept a pre-built path.  It builds all three and
proves they are different, three independent ways:

    1. all three fingerprints differ
    2. git says each patch changed files
    3. the files git changed are exactly the files the patch named
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from . import git_ops
from .hashing import analysis_source_hash, sha256_text
from .models import Arm, Instance, Profile
from .profile import is_skipped

GITHUB = "https://github.com/{repo}.git"


class ArmVerificationError(Exception):
    """Raised when the three arms are not provably three different trees."""


@dataclass
class ArmSet:
    instance: Instance
    profile: Profile
    base: Arm
    gold: Arm
    candidate: Arm
    workdir: Path

    def as_dict(self) -> dict[str, Arm]:
        return {"base": self.base, "gold": self.gold, "candidate": self.candidate}


def repo_cache_path(repo: str, cache_dir: Path) -> Path:
    return Path(cache_dir) / "repos" / f"{repo.replace('/', '__')}.git"


def arm_path(workdir: Path, instance_id: str, arm_name: str) -> Path:
    return Path(workdir) / instance_id / arm_name


def prepare_arms(
    instance: Instance,
    profile: Profile,
    cache_dir: Path | str = "cache",
    workdir: Path | str = "work",
    force: bool = False,
) -> ArmSet:
    """Build and verify the three arms.  The only entry point for Stage 2."""
    # Resolve to absolute paths immediately.  Several git commands below run
    # with cwd set to the bare repo, so a relative path here would resolve
    # against THAT directory instead of yours -- silently creating the arms in
    # the wrong place.
    cache_dir = Path(cache_dir).resolve()
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)

    bare = repo_cache_path(instance.repo, cache_dir)
    git_ops.clone_bare(GITHUB.format(repo=instance.repo), bare)
    git_ops.fetch_commit(bare, instance.base_commit)

    if force:
        # Unregister through git BEFORE deleting the folders.  A bare rmtree
        # leaves git's worktree registry pointing at paths that no longer
        # exist, and the next `worktree add` then refuses to run.
        for name in ("base", "gold", "candidate"):
            git_ops.remove_worktree(bare, arm_path(workdir, instance.instance_id, name))
        shutil.rmtree(workdir / instance.instance_id, ignore_errors=True)

    plan = [
        ("base", None),
        ("gold", instance.gold_patch),
        ("candidate", instance.candidate_patch),
    ]

    arms: dict[str, Arm] = {}
    for name, patch in plan:
        target = arm_path(workdir, instance.instance_id, name)
        git_ops.add_worktree(bare, target, instance.base_commit)

        # Remove OS/tool artefacts before patching or fingerprinting.  On
        # macOS, opening the folder in Finder writes a .DS_Store, which git
        # then reports as an untracked change.
        git_ops.clean_junk(target)

        apply_method = None
        if patch is not None:
            apply_method = git_ops.apply_patch(target, patch)

        source_hash, file_count = analysis_source_hash(target, profile)
        arms[name] = Arm(
            name=name,
            path=target,
            source_hash=source_hash,
            files_changed=git_ops.changed_files(target) if patch else (),
            patch_sha256=sha256_text(patch) if patch else None,
            patch_apply_method=apply_method,
            file_count=file_count,
        )

    arm_set = ArmSet(
        instance=instance,
        profile=profile,
        base=arms["base"],
        gold=arms["gold"],
        candidate=arms["candidate"],
        workdir=workdir,
    )
    verify_arms(arm_set)
    return arm_set


# --------------------------------------------------------------------------
# verification -- the point of this stage
# --------------------------------------------------------------------------

def verify_arms(arm_set: ArmSet) -> None:
    """Prove the three arms are three different, correctly-patched trees.

    Raises ArmVerificationError with an explanation of what went wrong.  Every
    check here exists because its absence would fail silently.
    """
    problems: list[str] = []
    instance, profile = arm_set.instance, arm_set.profile
    arms = arm_set.as_dict()

    # ---- check 0: every arm has files in it -------------------------------
    # An arm that fingerprints zero files is not a source tree.  Without this,
    # a mis-created worktree hashes "nothing" and looks like a valid arm.
    for name, arm in arms.items():
        if not arm.path.is_dir():
            problems.append(f"{name}: directory does not exist at {arm.path}")
        elif arm.file_count == 0:
            problems.append(
                f"{name}: fingerprinted 0 files at {arm.path} -- either the "
                f"worktree was not created, or package_roots/hash_extensions "
                f"in the {profile.repo} profile match nothing"
            )

    # ---- check 1: three distinct fingerprints -----------------------------
    # If two arms fingerprint the same, a patch did not land.  Catching this
    # here is what stops the "candidate removed everything" fake drift signal.
    hashes = {name: arm.source_hash for name, arm in arms.items()}
    if len(set(hashes.values())) != 3:
        same = [n for n in hashes if list(hashes.values()).count(hashes[n]) > 1]
        problems.append(
            f"arms {sorted(same)} have identical fingerprints -- a patch did not "
            f"apply, or it touched only files excluded from hash_extensions "
            f"(currently {profile.hash_extensions})"
        )

    # ---- check 2: git saw each patch change something ---------------------
    for name in ("gold", "candidate"):
        if not arms[name].files_changed:
            problems.append(f"{name}: git reports no changed files after applying the patch")

    # ---- check 3: patch claims match git reality --------------------------
    # Two independent readings of the same fact.  A patch that applies with
    # fuzz, or to an unexpected path, changes the fingerprint but fails here.
    patches = {"gold": instance.gold_patch, "candidate": instance.candidate_patch}
    for name, patch_text in patches.items():
        claimed = set(git_ops.files_in_patch(patch_text))
        actual = set(arms[name].files_changed)
        if claimed != actual:
            problems.append(
                f"{name}: patch/reality mismatch\n"
                f"    named in patch but not changed: {sorted(claimed - actual)}\n"
                f"    changed but not named in patch: {sorted(actual - claimed)}"
            )

    # ---- check 4: patch touches files the fingerprint ignores -------------
    # Not fatal, but it means check 1 is weaker than it looks for this
    # instance.  Say so out loud rather than letting it pass unnoticed.
    for name, patch_text in patches.items():
        for path in git_ops.files_in_patch(patch_text):
            if is_skipped(path, profile.skip_dirs):
                problems.append(
                    f"{name}: patch touches {path}, which skip_dirs excludes from "
                    f"the fingerprint -- fingerprint checks are unreliable here"
                )
            elif Path(path).suffix not in profile.hash_extensions:
                problems.append(
                    f"{name}: patch touches {path}, whose extension is not in "
                    f"hash_extensions {profile.hash_extensions} -- add it"
                )

    # ---- check 5: every arm is on the right commit ------------------------
    for name, arm in arms.items():
        head = git_ops.head_commit(arm.path)
        if not head.startswith(instance.base_commit[:7]):
            problems.append(
                f"{name}: worktree is at {head[:12]}, expected {instance.base_commit[:12]}"
            )

    if problems:
        raise ArmVerificationError(
            f"{instance.instance_id}: arm verification failed\n\n  - "
            + "\n\n  - ".join(problems)
        )


def cleanup_arms(instance_id: str, repo: str, cache_dir="cache", workdir="work") -> None:
    """Remove the three worktrees.  The bare clone cache is kept."""
    bare = repo_cache_path(repo, Path(cache_dir))
    for name in ("base", "gold", "candidate"):
        target = arm_path(Path(workdir), instance_id, name)
        if target.exists():
            git_ops.remove_worktree(bare, target)
    shutil.rmtree(Path(workdir) / instance_id, ignore_errors=True)