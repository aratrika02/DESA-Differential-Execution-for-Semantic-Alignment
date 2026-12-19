"""Pool of django / xarray / sphinx Verified instances not used in experiment-4b batches 00-10.

For each instance: OpenHands candidate patch (PatchDiff all_preds.jsonl), resolved or not
(results.json), patch cleaned by the Exp 1 rule (new files at the repo root removed) plus
patches containing binary files excluded (status=binary, as in Exp 1's sample.py), then:
  apply    git apply --check on the base-commit versions of the touched files (strict, then --recount)
  gold_eq  candidate and gold change the same files with the same added and removed lines
           (whitespace-normalised, blank lines ignored): a textual check, not semantic equivalence

    python experiment-6/exp_population/build_pool.py
"""
import csv, glob, json, re, subprocess, tempfile, shutil
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SUB = "20241029_OpenHands-CodeAct-2.1-sonnet-20241022"
PREDS = ROOT / f"patchdiff_extracted/PatchDiff/data/tool_results/{SUB}_verified/all_preds.jsonl"
REPOS = ROOT / "cache/repos"
OUT = Path(__file__).resolve().parent / "pool.csv"
OWNERS = ("django", "pydata", "sphinx-doc")

used = {l.strip() for f in glob.glob(str(ROOT / "experiment-4b/exp_population/batches/batch_*.txt"))
        for l in open(f) if l.strip()}
data = {d["instance_id"]: d for d in map(json.loads, open(ROOT / "cache/dataset/swe_bench_verified.jsonl"))}
preds = {d["instance_id"]: d.get("model_patch") or "" for d in map(json.loads, open(PREDS))}
res = json.load(open(ROOT / f"cache/{SUB}/results.json"))
resolved = set(res["resolved"]); nogen = set(res.get("no_generation", [])) | set(res.get("no_logs", []))
diff_lvl = {r["instance_id"]: r["difficulty"] for r in csv.DictReader(open(ROOT / "cache/dataset/verified_difficulty.csv"))}
dev_fail = set(json.load(open(ROOT / "patchdiff_extracted/PatchDiff/results/RQ1_OpenHands_runall.json")))


def sections(text):
    out, cur = [], None
    for line in text.splitlines(keepends=True):
        m = re.match(r"diff --git a/(\S+) b/(\S+)", line)
        if m:
            cur = {"old": m.group(1), "path": m.group(2), "text": "", "new": False, "binary": False}
            out.append(cur)
        if cur is None:
            continue
        cur["text"] += line
        if line.startswith("new file mode") or line.startswith("--- /dev/null"):
            cur["new"] = True
        if line.startswith("Binary files") or line.startswith("GIT binary patch"):
            cur["binary"] = True
    return out


def clean(text):
    secs = sections(text)
    keep = [s for s in secs if not s["binary"] and not (s["new"] and "/" not in s["path"])]
    return keep, any(s["binary"] for s in secs)


def lines(secs):
    sig = {}
    for s in secs:
        add, rem = Counter(), Counter()
        for l in s["text"].splitlines():
            if l.startswith(("+++", "---")):
                continue
            if l[:1] in "+-":
                t = re.sub(r"\s+", " ", l[1:]).strip()
                if t:
                    (add if l[0] == "+" else rem)[t] += 1
        sig[s["path"]] = (add, rem)
    return sig


def apply_check(iid, secs):
    d = data[iid]
    bare = REPOS / f"{d['repo'].replace('/', '__')}.git"
    tmp = Path(tempfile.mkdtemp(prefix="pool_"))
    try:
        for s in secs:
            if s["new"]:
                continue
            p = subprocess.run(["git", f"--git-dir={bare}", "show", f"{d['base_commit']}:{s['old']}"],
                               capture_output=True)
            if p.returncode != 0:
                return "fails", "missing base file " + s["old"]
            (tmp / s["old"]).parent.mkdir(parents=True, exist_ok=True)
            (tmp / s["old"]).write_bytes(p.stdout)
        patch = tmp / "_c.diff"
        patch.write_text("".join(s["text"] for s in secs))
        for method, extra in (("strict", []), ("recount", ["--recount"])):
            r = subprocess.run(["git", "apply", "--check", "--whitespace=nowarn", *extra, patch.name],
                               cwd=tmp, capture_output=True, text=True)
            if r.returncode == 0:
                return "applies", method
        return "fails", (r.stderr.strip().splitlines() or [""])[0][:200]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


rows = []
for iid in sorted(data):
    if iid.split("__")[0] not in OWNERS or iid in used:
        continue
    rec = {"instance_id": iid, "repo": iid.split("__")[0], "difficulty": diff_lvl.get(iid, ""),
           "resolved": "resolved" if iid in resolved else ("no_generation" if iid in nogen else "unresolved"),
           "dev_test_fail": iid in dev_fail}
    text = preds.get(iid, "")
    secs, had_bin = clean(text) if text.strip() else ([], False)
    rec["had_binary"] = had_bin
    if not text.strip():
        rec.update(status="no_patch")
    elif had_bin:                                # Exp 1 rule: patches with binary files are not used
        rec.update(status="binary")
    elif rec["resolved"] == "no_generation":   # no SWE-bench outcome (no_logs), e.g. django-13807
        rec.update(status="no_outcome")
    elif not secs:
        rec.update(status="scratch_only")
    else:
        rec["files"] = ";".join(s["path"] for s in secs)
        rec["test_or_doc_files"] = sum(bool(re.search(r"(^|/)(tests?|docs?)/|test_[^/]*\.py$", s["path"])) for s in secs)
        apply, how = apply_check(iid, secs)
        rec.update(apply=apply, apply_note=how)
        gold = lines(sections(data[iid]["patch"]))
        cand = lines(secs)
        rec["same_files_as_gold"] = set(cand) == set(gold)
        rec["gold_equivalent"] = cand == gold
        rec["status"] = "ok" if apply == "applies" and not rec["gold_equivalent"] else (
            "gold_equivalent" if rec["gold_equivalent"] else "apply_fails")
    rows.append(rec)

cols = ["instance_id", "repo", "resolved", "status", "apply", "apply_note", "gold_equivalent",
        "same_files_as_gold", "had_binary", "test_or_doc_files", "dev_test_fail", "difficulty", "files"]
with OUT.open("w", newline="") as h:
    w = csv.DictWriter(h, fieldnames=cols); w.writeheader()
    w.writerows({c: r.get(c, "") for c in cols} for r in rows)
print(len(used), "used;", len(rows), "candidates ->", OUT)
print(Counter(r["status"] for r in rows))
