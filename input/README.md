# SDSL — Input Layer (Stages 0–2)

Gets the right code onto disk and **proves** it is the right code.

No analysis happens here. That is deliberate: if the three source trees are
wrong, every fact produced later is confidently wrong, and nothing will look
broken.

---

## What it does

| Stage | Module | Job |
|---|---|---|
| 0 | `loader.py` | Load one instance + one candidate patch. Drop the answer. |
| 1 | `profile.py` | Per-repo settings. Where code lives, what to expect. |
| 2 | `checkout.py` | Build three source trees and verify them five ways. |

Output: three folders (`base`, `gold`, `candidate`) plus `input_manifest.json`.

---

## Setup

```bash
cd SDSL                      # the repository root

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. cache the dataset once (needs network). Answer fields are stripped here.
python -m input.scripts.cache_dataset

# 2. fetch candidate patches for the six seed instances
bash input/scripts/fetch_artifacts.sh --seeds

# 3. check you are ready
python -m input.cli doctor
```

---

## Running it

```bash
# one instance
python -m input.cli prepare django__django-14434

# all six seeds — this is your Stage 2 gate
python -m input.cli prepare --all-seeds

# rebuild worktrees from scratch
python -m input.cli prepare django__django-14434 --force

# draft a profile for a new repo
python -m input.cli detect-profile astropy/astropy --repo-path work/.../base

# free the disk
python -m input.cli clean django__django-14434
```

Expected output:

```
== django__django-14434
   repo         django/django
   base_commit  0be51d2226fc
   base       ab00c0b3f55b    2812 files  -
   gold       22e61deec230    2812 files  1 file(s) changed
   candidate  2a4e9fea7317    2812 files  1 file(s) changed
       g: django/db/backends/base/schema.py
       c: django/db/backends/ddl_references.py
```

Three different fingerprints. That is the point of the stage.

---

## Tests

```bash
python -m pytest input/tests -q
```

29 tests, all offline — they build a miniature git repo rather than cloning
Django.

### What each gate proves

**Stage 0 — the firewall.**
`test_patch`, `FAIL_TO_PASS` and `PASS_TO_PASS` tell you which tests the real
fix makes pass. That is the answer. If it reaches an analyser or an LLM judge,
every result downstream is worthless.

Two layers of defence:
- `sanitise_row()` keeps an allow-list, then asserts the deny-list is empty.
- `Instance` uses `extra="forbid"`, so a leak raises instead of passing quietly.

And the cache written by `cache_dataset.py` **never contains those fields on
disk**. Even reading the cache directly cannot leak the answer.

**Stage 1 — opaque extensions must also be fingerprinted.**
`Profile` refuses to load if an extension is in `opaque_extensions` but not in
`hash_extensions`. See the next section for why.

**Stage 2 — six checks, each guarding a silent failure.**

| # | Check | The failure it prevents |
|---|---|---|
| 0 | Every arm has files in it | A worktree that was never created. Fingerprinting an absent directory returns the hash of nothing, which looks like a valid arm. |
| 1 | Three distinct fingerprints | A patch did not apply. Undetected, this makes candidate look like it deleted everything gold added — perfect fabricated drift. |
| 2 | Git reports changed files | Patch applied to nothing. |
| 3 | Patch claims == git reality | Fuzzy or misapplied patch. Two independent readings of the same fact. |
| 4 | Patch does not touch ignored files | Check 1 is weaker than it looks for this instance. Says so out loud. |
| 5 | Every arm is on `base_commit` | Analysing `main` instead of the pinned commit. |

Check 3 is why we read the diff *and* ask git. If those two disagree, something
applied wrong and you want to know immediately.

---

## Why `hash_extensions` is wider than what we analyse

Suppose a gold patch touches only a `.pyi` stub file. If the fingerprint
covered just `.py`, base and gold would fingerprint **identically**, and the
layer would conclude the patch failed to apply.

The test `test_pyi_only_patch_is_INVISIBLE_when_hash_extensions_is_too_narrow`
demonstrates the failure deliberately, so you can see it. The error reads:

```
arms ['base', 'gold'] have identical fingerprints -- a patch did not apply,
or it touched only files excluded from hash_extensions (currently ['.py'])

gold: patch touches mypkg/core.pyi, whose extension is not in
hash_extensions ['.py'] -- add it
```

Same rule, different reason, for scikit-learn: `.pyx` files appear in **both**
`hash_extensions` and `opaque_extensions`. We cannot read Cython, but a patch
touching it must still change the fingerprint. Later, that distinction becomes
an `absent` gap (no evidence can exist) rather than a `degraded` one (less
confident).

---

## Disk layout

```
SDSL/
  input/                 this layer
    profiles/            one YAML per repo — hand-checked, committed
    scripts/
      fetch_artifacts.sh
      cache_dataset.py
    tests/
  cache/
    dataset/swe_bench_verified.jsonl     answer fields already stripped
    repos/django__django.git             one bare clone per repo
    <submission>/logs/<instance>/patch.diff
  work/
    <instance_id>/
      base/  gold/  candidate/
      input_manifest.json
  static_analysis/       Stages 3+ go here
```

One **bare clone** per repo (history only, no files), with three cheap
worktrees hanging off it. Django is ~400MB; three full clones per instance
would be unworkable.

Worktrees are disposable. Everything needed to rebuild one is in the manifest:
`(repo, base_commit, patch_sha256)`.

---

## Profiles

Six shipped, chosen to cover different failure modes:

| Profile | Why it is here |
|---|---|
| `django` | Metaclasses, descriptors, lazy objects — the hard case |
| `sympy` | Multiple dispatch, `sympify` coercion |
| `xarray` | Runtime dtypes, `**kwargs` passthrough |
| `sphinx` | Extension registry, dynamic imports |
| `requests` | Easy mode. If the pipeline is noisy here, it is broken |
| `scikit-learn` | Cython — evidence chains end, they do not degrade |

Adding a repo means adding a YAML file, never new code. That is what makes
this work on any SWE-bench instance rather than only the hand-worked ones.

**Review auto-detected profiles by hand before committing them.** A profile
that changes between runs makes fingerprints change between runs, which breaks
every comparison built on top.

---

## Note on the folder name

`input/` shadows nothing important — Python's `input()` is a builtin function,
not a module, so a package by that name is legal. Run everything as
`python -m input.cli ...` from the `SDSL` root.

---

## Next: Stage 3

The data model — `Fact`, `Gap`, `Symbol` — in `static_analysis/`. The rule
that matters there: fact identity excludes line numbers, so applying a patch
does not make every fact in a file look different.
