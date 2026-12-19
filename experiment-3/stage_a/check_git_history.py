"""Check (and optionally clean) git history in SWE-bench images on Modal.

    python experiment-3/stage_a/check_git_history.py --ids django__django-14434
    python experiment-3/stage_a/check_git_history.py --batch 00 --clean

Without --clean: reports what an agent could see. With --clean: also removes
every ref except HEAD's branch, expires reflogs, prunes unreachable objects,
then checks again. Each sandbox is terminated afterwards.
Writes outputs/stage_a/<id>/git_history_check.json. No LLM calls.
"""

from __future__ import annotations

import argparse

from common import batch_ids, instance_dir, load_config, read_json, write_json
from sandbox import InstanceSandbox, history_is_clean


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch")
    group.add_argument("--ids", nargs="+")
    parser.add_argument("--clean", action="store_true")
    args = parser.parse_args()
    cfg = load_config()["sandbox"]
    for iid in (batch_ids(args.batch) if args.batch else args.ids):
        base = read_json(instance_dir(iid) / "instance.json")["base_commit"]
        record = {"instance_id": iid, "base_commit": base}
        try:
            with InstanceSandbox(iid, cfg) as sb:
                record["image"], record["start_seconds"] = sb.image, sb.start_seconds
                record["before"] = sb.git_state()
                record["head_vs_base"] = sb.compare_to_base(base)
                record["problems_before"] = history_is_clean(record["before"], base,
                                                             record["head_vs_base"],
                                                             cfg.get("allowed_head_changes", ()))
                if args.clean:
                    result = sb.clean_git_history()
                    record["clean_exit_code"] = result["exit_code"]
                    record["clean_stderr"] = result["stderr"][-2000:]
                    record["clean_seconds"] = result["seconds"]
                    record["after"] = sb.git_state()
                    record["head_vs_base_after"] = sb.compare_to_base(base)
                    record["problems_after"] = history_is_clean(record["after"], base,
                                                                record["head_vs_base_after"],
                                                                cfg.get("allowed_head_changes", ()))
        except Exception as exc:  # report and continue with the next instance
            record["error"] = f"{type(exc).__name__}: {exc}"
        write_json(instance_dir(iid) / "git_history_check.json", record)
        if "error" in record:
            print(f"{iid}: ERROR {record['error']}")
            continue
        b = record["before"]
        print(f"{iid}: start {record['start_seconds']}s | refs {len(b['refs'])}, "
              f"outside-HEAD commits {b['commits_not_in_head_history']}, "
              f"problems: {record['problems_before'] or 'none'}")
        hb = record["head_vs_base"]
        print(f"    HEAD vs base: base in history {hb['base_is_ancestor_of_head']}, "
              f"commits base..HEAD {hb['commits_base_to_head']}, same files {hb['tree_equal_to_base']}, "
              f"content changes {len(hb['content_changed_files'].split()) if hb['content_changed_files'] else 0}, "
              f"permission-only changes {hb['mode_only_changes']}")
        print("    " + hb["recent_log"].replace("\n", "\n    "))
        if hb["diff_stat_base_to_head"]:
            print("    diff base..HEAD:\n    " + hb["diff_stat_base_to_head"].replace("\n", "\n    "))
            if hb["diff_base_to_head"]:
                print("    content diff (first 200 lines):\n    " + hb["diff_base_to_head"].replace("\n", "\n    "))
        if args.clean:
            print(f"    after clean ({record['clean_seconds']}s): "
                  f"{record['problems_after'] or 'clean'}")


if __name__ == "__main__":
    main()
