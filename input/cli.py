"""Command line for the input layer.

    python -m input.cli prepare django__django-14434
    python -m input.cli prepare --all-seeds
    python -m input.cli detect-profile django/django --repo-path work/.../base
    python -m input.cli doctor
    python -m input.cli clean django__django-14434
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .checkout import ArmVerificationError, cleanup_arms, prepare_arms
from .loader import ArtifactMissing, InstanceNotFound, load_instance
from .profile import ProfileNotFound, detect_profile, load_profile, save_profile

DEFAULT_SUBMISSION = "20241029_OpenHands-CodeAct-2.1-sonnet-20241022"

# The six instances you have already worked by hand.  These are the ground
# truth for every gate in this layer.
SEED_INSTANCES = [
    "django__django-13406",
    "django__django-12663",
    "django__django-14434",
    "pydata__xarray-6461",
    "sympy__sympy-17630",
    "sphinx-doc__sphinx-8035",
]


def cmd_prepare(args) -> int:
    ids = SEED_INSTANCES if args.all_seeds else args.instance_id
    if not ids:
        print("give an instance id, or --all-seeds", file=sys.stderr)
        return 2

    failures = 0
    for instance_id in ids:
        print(f"\n== {instance_id}")
        try:
            instance = load_instance(instance_id, args.submission, args.cache)
            profile = load_profile(instance.repo)
            arms = prepare_arms(
                instance, profile,
                cache_dir=args.cache, workdir=args.work, force=args.force,
            )
        except (InstanceNotFound, ArtifactMissing, ProfileNotFound) as exc:
            print(f"   INPUT ERROR: {exc}", file=sys.stderr)
            failures += 1
            continue
        except ArmVerificationError as exc:
            print(f"   VERIFICATION FAILED\n{exc}", file=sys.stderr)
            failures += 1
            continue

        print(f"   repo         {instance.repo}")
        print(f"   base_commit  {instance.base_commit[:12]}")
        for name, arm in arms.as_dict().items():
            changed = f"{len(arm.files_changed)} file(s) changed" if arm.files_changed else "-"
            print(f"   {name:<10} {arm.short_hash()}  {arm.file_count:>6} files  {changed}")
            if arm.patch_apply_method == "recount":
                print(f"   NOTE: {name} patch applied with git apply --recount "
                      f"(strict apply failed on hunk line counts; no fuzz)")
        for name in ("gold", "candidate"):
            for path in arms.as_dict()[name].files_changed:
                print(f"       {name[0]}: {path}")

        manifest = Path(args.work) / instance_id / "input_manifest.json"
        manifest.write_text(json.dumps({
            "instance_id": instance.instance_id,
            "repo": instance.repo,
            "base_commit": instance.base_commit,
            "submission": instance.candidate_submission,
            "profile": profile.model_dump(),
            "arms": {
                name: {
                    "path": str(arm.path),
                    "source_hash": arm.source_hash,
                    "patch_sha256": arm.patch_sha256,
                    "patch_apply_method": arm.patch_apply_method,
                    "files_changed": list(arm.files_changed),
                    "file_count": arm.file_count,
                }
                for name, arm in arms.as_dict().items()
            },
        }, indent=2, sort_keys=True), encoding="utf-8")
        print(f"   manifest     {manifest}")

    if failures:
        print(f"\n{failures} of {len(ids)} instance(s) failed", file=sys.stderr)
        return 1
    print(f"\nall {len(ids)} instance(s) prepared and verified")
    return 0


def cmd_detect_profile(args) -> int:
    profile = detect_profile(args.repo, Path(args.repo_path))
    path = save_profile(profile)
    print(f"wrote draft -> {path}\n")
    print(path.read_text(encoding="utf-8"))
    print("REVIEW THIS BY HAND before using it. Check package_roots and skip_dirs.")
    return 0


def cmd_doctor(args) -> int:
    from .loader import candidate_patch_path, dataset_cache_path
    ok = True

    ds = dataset_cache_path(Path(args.cache))
    if ds.exists():
        n = sum(1 for line in ds.open(encoding="utf-8") if line.strip())
        print(f"[ok]   dataset cache: {n} rows at {ds}")
    else:
        print(f"[MISS] dataset cache absent. Run: python -m input.scripts.cache_dataset")
        ok = False

    for instance_id in SEED_INSTANCES:
        patch = candidate_patch_path(instance_id, args.submission, Path(args.cache))
        mark = "ok  " if patch.exists() else "MISS"
        print(f"[{mark}] candidate patch: {instance_id}")
        ok = ok and patch.exists()

    from .profile import PROFILE_DIR
    profiles = sorted(p.stem for p in PROFILE_DIR.glob("*.yaml"))
    print(f"[ok]   profiles present: {', '.join(profiles) or '(none)'}")

    print("\nready" if ok else "\nnot ready -- see MISS lines above")
    return 0 if ok else 1


def cmd_clean(args) -> int:
    from .loader import load_row
    for instance_id in args.instance_id:
        row = load_row(instance_id, Path(args.cache))
        cleanup_arms(instance_id, row["repo"], args.cache, args.work)
        print(f"cleaned {instance_id}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="input", description=__doc__)
    parser.add_argument("--cache", default="cache")
    parser.add_argument("--work", default="work")
    parser.add_argument("--submission", default=DEFAULT_SUBMISSION)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("prepare", help="build and verify the three arms")
    p.add_argument("instance_id", nargs="*")
    p.add_argument("--all-seeds", action="store_true")
    p.add_argument("--force", action="store_true", help="rebuild existing worktrees")
    p.set_defaults(func=cmd_prepare)

    p = sub.add_parser("detect-profile", help="draft a profile for a repo")
    p.add_argument("repo")
    p.add_argument("--repo-path", required=True)
    p.set_defaults(func=cmd_detect_profile)

    p = sub.add_parser("doctor", help="check the layer is ready to run")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("clean", help="remove worktrees for an instance")
    p.add_argument("instance_id", nargs="+")
    p.set_defaults(func=cmd_clean)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
