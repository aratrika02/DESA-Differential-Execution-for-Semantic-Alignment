"""Command line for the static evidence layer.

The usual way to run it -- everything Stage 0 needs, with a saved log:

    python -m static_analysis.cli run django__django-14434
    python -m static_analysis.cli run $(cat seeds/batch_06_intent.txt)
    python -m static_analysis.cli report django__django-14434   # reprint the Stage 0 summary
    python -m static_analysis.cli logs django__django-14434     # show the latest saved log

`run` = extract -> relate -> diff -> Stage 0 summary, logged to
logs/scope/<instance>/<timestamp>.log (and latest.log).  It is the same command
as ``python -m scope_analysis.cli run``, which is kept as an alias.

The individual steps:

    python -m static_analysis.cli extract django__django-14434
    python -m static_analysis.cli extract django__django-14434 --arm gold
    python -m static_analysis.cli changed django__django-14434

`extract` runs the analysers on each prepared arm and writes fact files.
`changed` answers the question Stage 4 exists for: which SYMBOLS did each
patch change, and did gold and candidate touch the same ones?
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from input.profile import load_profile
from .changes import compare_definitions, changed_qnames, seed_facts, seed_spans
from .diff import delta
from .extractors.cst import LibCSTExtractor
from .extractors.comments import patch_documents
from .extractors.patch_facts import file_facts, listing
from .factset import FactSet, GapIndex
from .keys import evidence_key
from .normalize import audit, normalise
from .schema import FactKind

ARMS = ("base", "gold", "candidate")


def load_manifest(instance_id: str, workdir: Path) -> dict:
    path = Path(workdir) / instance_id / "input_manifest.json"
    if not path.exists():
        raise SystemExit(
            f"no prepared arms for {instance_id}\n"
            f"run: python -m input.cli prepare {instance_id}"
        )
    return json.loads(path.read_text(encoding="utf-8"))


def output_dir(instance_id: str, outputs: Path) -> Path:
    return Path(outputs) / "static" / instance_id


# --------------------------------------------------------------------------

def cmd_extract(args) -> int:
    manifest = load_manifest(args.instance_id, args.work)
    profile = load_profile(manifest["repo"])
    extractor = LibCSTExtractor()
    out = output_dir(args.instance_id, args.outputs)

    print(f"== {args.instance_id}   ({manifest['repo']})")
    caps = extractor.capabilities(profile)
    print(f"   libcst {extractor.version}: "
          + ", ".join(f"{k.value}={v}" for k, v in caps.items()))

    wanted = ARMS if args.arm == "all" else (args.arm,)
    listings: dict[str, set[str]] = {}
    roots: dict[str, Path] = {}
    spans: dict[str, dict] = {}
    modules: dict[str, dict] = {}
    body_hashes: dict[str, dict[str, str]] = {}
    arm_facts: dict[str, FactSet] = {}

    for arm in wanted:
        info = manifest["arms"][arm]
        root = Path(info["path"])
        roots[arm] = root
        if not root.is_dir():
            print(f"   {arm}: MISSING at {root}", file=sys.stderr)
            return 1

        key = evidence_key(info["source_hash"], profile,
                           extractor.name, extractor.version)
        arm_out = out / arm
        facts_path = arm_out / "libcst_facts.json"

        if facts_path.exists() and not args.force:
            cached = json.loads((arm_out / "meta.json").read_text())
            if cached.get("evidence_key") == key:
                facts = FactSet.read(facts_path)
                arm_facts[arm] = facts
                print(f"   {arm:<10} {len(facts):>7} facts  (cached)")
                listings[arm] = listing(root, profile)
                body_hashes[arm] = _body_hashes(facts)
                spans[arm], modules[arm] = _spans_from(facts)
                continue

        result = extractor.run(root, profile)
        listings[arm] = listing(root, profile)

        # Strip anything machine-specific BEFORE the facts are written, so
        # what lands on disk depends on the code and nothing else.
        facts = FactSet(normalise(result.facts, root))
        arm_facts[arm] = facts
        leaks = audit(facts)
        if leaks:
            print(f"   {arm}: WARNING {len(leaks)} machine-specific value(s) "
                  f"survived normalisation", file=sys.stderr)
            for leak in leaks[:3]:
                print(f"      {leak}", file=sys.stderr)
        facts.write(facts_path)
        GapIndex(result.gaps).to_json()
        (arm_out / "libcst_gaps.json").write_text(
            GapIndex(result.gaps).to_json(), encoding="utf-8")
        (arm_out / "meta.json").write_text(json.dumps({
            "arm": arm,
            "source_hash": info["source_hash"],
            "evidence_key": key,
            "tool": extractor.name,
            "tool_version": extractor.version,
            "files_seen": result.files_seen,
            "files_failed": result.files_failed,
            "seconds": round(result.seconds, 2),
            "capabilities": {k.value: v for k, v in caps.items()},
        }, indent=2, sort_keys=True), encoding="utf-8")

        body_hashes[arm] = _body_hashes(facts)
        spans[arm] = result.spans_by_file
        modules[arm] = result.module_by_file

        print(f"   {arm:<10} {len(facts):>7} facts  {len(result.gaps):>4} gaps  "
              f"{result.files_seen} files  {result.seconds:.1f}s")

    # Derived artefacts are rewritten every run, never left behind.
    #
    # A stale file is worse than a missing one: after the comment noise rules
    # landed, gold produced zero documents, no file was written, and `diff`
    # happily read the PREVIOUS run's documents.json -- reporting six section
    # dividers that the current run had correctly filtered out. Silent, and
    # exactly the failure this layer exists to prevent.
    for arm in wanted:
        for stale in ("patch_facts.json", "documents.json"):
            (out / arm / stale).unlink(missing_ok=True)

    # file-level facts need no analyser
    if len(listings) == 3:
        for arm in ("gold", "candidate"):
            extra = file_facts(listings["base"], listings[arm])
            if extra:
                FactSet(extra).write(out / arm / "patch_facts.json")
                for fact in extra:
                    print(f"       {arm}: {fact.kind.value} {fact.subject.qname}")

    # Comments and docstrings, scoped to the symbols the patch changed.
    # Whole-repo collection produced 710 comment facts on requests alone for
    # two useful rows, so this runs only over changed files, after `defines`
    # has told us which symbols moved.
    if len(arm_facts) == 3:
        for arm in ("gold", "candidate"):
            changed = changed_qnames(compare_definitions(
                arm_facts["base"], arm_facts[arm]
            ))
            docs = patch_documents(
                arm_root=roots[arm],
                base_root=roots["base"],
                changed_files=list(manifest["arms"][arm]["files_changed"]),
                changed_symbols=changed,
                spans_by_file=spans[arm],
                module_by_file=modules[arm],
                include_pre_existing=args.pre_existing,
            )
            if not docs:
                print(f"       {arm}: 0 document(s)")
            else:
                FactSet(normalise(docs, roots[arm])).write(out / arm / "documents.json")
                by_status: dict[str, int] = {}
                for doc in docs:
                    status = doc.attrs["status"]
                    by_status[status] = by_status.get(status, 0) + 1
                detail = ", ".join(f"{n} {k}" for k, n in sorted(by_status.items()))
                print(f"       {arm}: {len(docs)} document(s) -- {detail}")

        # Stage 0 is a derived, deterministic view of the same evidence.  It
        # is rewritten after every complete extraction so it cannot become a
        # stale side file that disagrees with the LibCST facts.
        from scope_analysis.stage0 import build_instance
        build_instance(args.instance_id, manifest, out, profile)

    print(f"   -> {out}")
    return 0


def cmd_changed(args) -> int:
    """Which symbols did each patch change, and do the two overlap?"""
    out = output_dir(args.instance_id, args.outputs)
    try:
        arms = {a: FactSet.read(out / a / "libcst_facts.json") for a in ARMS}
    except FileNotFoundError:
        raise SystemExit(f"run: python -m static_analysis.cli extract {args.instance_id}")

    changed: dict[str, set[str]] = {}
    comment_only: dict[str, set[str]] = {}

    for arm in ("gold", "candidate"):
        structural = compare_definitions(arms["base"], arms[arm])
        changed[arm] = changed_qnames(structural)
        comment_only[arm] = {
            change.qname for change in structural
            if change.change == "documentation_only"
        }

    print(f"== {args.instance_id}\n")
    for arm in ("gold", "candidate"):
        print(f"   {arm} changed {len(changed[arm])} symbol(s):")
        for qname in sorted(changed[arm]):
            print(f"       {qname}")
        if comment_only[arm]:
            print(f"   {arm} comment/docstring-only changes "
                  f"({len(comment_only[arm])}) -- INTENT LEAK RISK:")
            for qname in sorted(comment_only[arm]):
                print(f"       {qname}")
        print()

    shared = changed["gold"] & changed["candidate"]
    only_gold = changed["gold"] - changed["candidate"]
    only_cand = changed["candidate"] - changed["gold"]

    print("   Q2 -- did they fix the same place?  (directly changed symbols)")
    print(f"       both:           {len(shared)}   {sorted(shared)}")
    print(f"       gold only:      {len(only_gold)}   {sorted(only_gold)}")
    print(f"       candidate only: {len(only_cand)}   {sorted(only_cand)}")
    if not shared and (only_gold or only_cand):
        print("\n       -> DISJOINT: the patches touch no symbol in common.")
    elif only_cand:
        print("\n       -> candidate changed symbols gold did not.")
    return 0


def _changed_leaf_symbols(base: dict[str, str], current: dict[str, str]) -> set[str]:
    """Changed symbols for one arm, with structural containers removed.

    This must run before the gold/candidate union.  A class may be the actual
    candidate change while a method of that class is the actual gold change;
    applying the leaf rule after union would incorrectly discard the class.
    """
    marked = {q for q, h in current.items() if q in base and base[q] != h}
    marked |= set(current) - set(base)

    # Anonymous children (`where.<lambda#1>`) do not make their parent a
    # container: the lambda lives inside the parent's span, so keeping both
    # costs nothing and dropping the parent would lose the enclosing function.
    real = {q for q in marked if ".<" not in q}
    return {
        q for q in marked
        if not any(other != q and other.startswith(q + ".") for other in real)
    }


def _changed_symbols(out: Path) -> set[str]:
    """Every symbol either patch changed, from patch-owned LibCST evidence.

    Kept for the descriptive cross-patch commands and backwards-compatible
    callers.  CodeQL extraction itself uses per-arm, per-side seed manifests;
    it does not use this union.
    """
    facts = {arm: FactSet.read(out / arm / "libcst_facts.json") for arm in ARMS}
    symbols: set[str] = set()
    for arm in ("gold", "candidate"):
        symbols |= changed_qnames(compare_definitions(facts["base"], facts[arm]))
    return symbols


def _arm_definition_changes(out: Path, arm: str):
    base = FactSet.read(out / "base" / "libcst_facts.json")
    current = FactSet.read(out / arm / "libcst_facts.json")
    return compare_definitions(base, current)


def _exact_seed_spans(seed_definitions, all_facts: FactSet) -> list[tuple[str, int, int]]:
    """Translate stable definition records into exact CodeQL seed spans.

    Delegates to `changes.seed_spans` so the Stage 0 seed manifest and the
    spans CodeQL actually receives can never disagree.
    """
    return seed_spans(seed_definitions, all_facts)


def cmd_relate(args) -> int:
    """Run CodeQL independently for base↔gold and base↔candidate."""
    from .extractors.codeql import CodeQLExtractor, SpanIndex, find_codeql

    manifest = load_manifest(args.instance_id, args.work)
    profile = load_profile(manifest["repo"])
    out = output_dir(args.instance_id, args.outputs)

    if not (out / "gold" / "libcst_facts.json").exists():
        raise SystemExit(
            f"run this first:\n"
            f"  python -m static_analysis.cli extract {args.instance_id}"
        )

    print(f"== {args.instance_id}   ({manifest['repo']})")
    if not find_codeql(args.codeql):
        print("   codeql is not on PATH -- every relational fact will be a gap,\n"
              "   which is reported honestly but is not what you want. Install the\n"
              "   CLI and re-run.", file=sys.stderr)
    structures = {
        arm: FactSet.read(out / arm / "libcst_facts.json") for arm in ARMS
    }
    compatibility_base: list = []
    compatibility_gaps = []

    def run_side(pair_arm: str, source_arm: str, seeds_for_side, prefix: str):
        root = Path(manifest["arms"][source_arm]["path"])
        structural = structures[source_arm]
        destination = out / pair_arm
        facts_name = f"{prefix}codeql_facts.json"
        gaps_name = f"{prefix}codeql_gaps.json"
        meta_name = f"{prefix}codeql_meta.json"
        qnames = sorted({fact.subject.qname for fact in seeds_for_side})
        spans = _exact_seed_spans(seeds_for_side, structural)

        if not seeds_for_side:
            FactSet().write(destination / facts_name)
            (destination / gaps_name).write_text("[]", encoding="utf-8")
            (destination / meta_name).write_text(json.dumps({
                "arm": source_arm,
                "pair": pair_arm,
                "expected_empty_seed_set": True,
                "seeds": [],
                "seed_spans": [],
                "queries": [],
                "capabilities": {},
            }, indent=2, sort_keys=True), encoding="utf-8")
            return FactSet(), []

        index = SpanIndex.from_facts(structural, profile.package_roots)
        extractor = CodeQLExtractor(
            span_index=index,
            seed_qnames=qnames,
            seed_spans=spans,
            cache_dir=args.cache,
            binary=args.codeql,
        )
        result = extractor.run(root, profile)
        facts = FactSet(normalise(result.facts, root))
        leaks = audit(facts)
        if leaks:
            print(f"   {pair_arm}/{source_arm}: WARNING {len(leaks)} "
                  "machine-specific value(s) survived", file=sys.stderr)
        facts.write(destination / facts_name)
        (destination / gaps_name).write_text(
            GapIndex(result.gaps).to_json(), encoding="utf-8"
        )
        (destination / meta_name).write_text(json.dumps({
            "arm": source_arm,
            "pair": pair_arm,
            "source_hash": manifest["arms"][source_arm]["source_hash"],
            "tool": extractor.name,
            "tool_version": extractor.version,
            "seeds": qnames,
            "seed_spans": [list(item) for item in spans],
            "queries": extractor.queries,
            "capabilities": {
                key.value: value for key, value in extractor.capabilities(profile).items()
            },
            "seconds": round(result.seconds, 2),
        }, indent=2, sort_keys=True), encoding="utf-8")
        print(f"   {pair_arm:<10} {source_arm:<9} {len(qnames):>3} seed symbol(s), "
              f"{len(spans):>3} exact span(s), {len(facts):>5} fact(s)")
        return facts, list(result.gaps)

    for arm in ("gold", "candidate"):
        changes = compare_definitions(structures["base"], structures[arm])
        base_seeds = seed_facts(changes, "base")
        patched_seeds = seed_facts(changes, "arm")
        print(f"   {arm} pair: {len(base_seeds)} base seed definition(s), "
              f"{len(patched_seeds)} patched seed definition(s)")
        base_pair_facts, base_pair_gaps = run_side(
            arm, "base", base_seeds, "base_"
        )
        run_side(arm, arm, patched_seeds, "")
        compatibility_base.extend(base_pair_facts)
        compatibility_gaps.extend(base_pair_gaps)

    # Existing intent-comparison code uses one common-base relationship file.
    # Preserve that descriptive union, but do not use it for either arm's
    # independent delta or Stage 0 profile.
    FactSet(compatibility_base).write(out / "base" / "codeql_facts.json")
    (out / "base" / "codeql_gaps.json").write_text(
        GapIndex(compatibility_gaps).to_json(), encoding="utf-8"
    )
    (out / "base" / "codeql_meta.json").write_text(json.dumps({
        "arm": "base",
        "purpose": "cross_patch_descriptive_union_only",
        "pairs": ["gold", "candidate"],
    }, indent=2, sort_keys=True), encoding="utf-8")

    from scope_analysis.stage0 import build_instance
    build_instance(args.instance_id, manifest, out, profile)

    print(f"   -> {out}")
    return 0


RELATION_ORDER = (
    FactKind.CALLS, FactKind.PASSES, FactKind.CONTROLS, FactKind.MAY_FLOW_TO,
    FactKind.STATICALLY_REACHABLE_FROM, FactKind.READS, FactKind.WRITES,
    FactKind.DEPENDS_ON,
)


def _is_property_definition(facts: FactSet, qname: str) -> bool:
    """Whether a qname denotes a property-like descriptor in LibCST facts."""
    for fact in facts.of_kind(FactKind.DEFINES):
        if fact.subject.qname != qname:
            continue
        for decorator in fact.attrs.get("decorators", "").split(","):
            decorator = decorator.strip()
            name = decorator.rsplit(".", 1)[-1]
            if name in {"property", "cached_property"}:
                return True
            if decorator.endswith((".getter", ".setter", ".deleter")):
                return True
    return False


def _caller_counts_text(
    facts: FactSet, qname: str, direct: list[str], inbound: list[str]
) -> str:
    """Render call counts without treating descriptor reads as missing calls."""
    if _is_property_definition(facts, qname):
        return "N/A direct, N/A within depth 3 (property access is not a call edge)"
    return f"{len(direct)} direct, {len(inbound)} within depth 3"


def cmd_relations(args) -> int:
    """How do gold's sites and candidate's sites relate to each other?

    This is what the CodeQL layer was added for, and it is NOT a delta.
    django-14434 is the case that makes the distinction: gold rewrites the
    arguments passed to a call, which changes no relation at all, so the
    relational delta for gold is empty. The finding lives in the BASE arm --
    in how the symbol gold changed relates to the symbol the candidate
    changed, before either patch touched anything.

    "The two patches touch disjoint symbols" and "one patch fixed the caller,
    the other fixed the callee" are different statements, and only the second
    one matches what the hand-written obligation checker concluded. A delta
    can only ever produce the first.
    """
    out = output_dir(args.instance_id, args.outputs)
    try:
        facts = {a: FactSet.read(out / a / "libcst_facts.json") for a in ARMS}
    except FileNotFoundError:
        raise SystemExit(f"run: python -m static_analysis.cli extract {args.instance_id}")

    base_relations = out / "base" / "codeql_facts.json"
    if not base_relations.exists():
        raise SystemExit(f"run: python -m static_analysis.cli relate {args.instance_id}")
    relations = FactSet.read(base_relations)

    changed: dict[str, set[str]] = {}
    for arm in ("gold", "candidate"):
        changed[arm] = changed_qnames(compare_definitions(facts["base"], facts[arm]))

    print(f"== {args.instance_id}\n")
    print(f"   gold changed       {', '.join(sorted(changed['gold'])) or '-'}")
    print(f"   candidate changed  {', '.join(sorted(changed['candidate'])) or '-'}")

    shared = changed["gold"] & changed["candidate"]
    print(f"   changed by both    {', '.join(sorted(shared)) or '-'}\n")

    # Every relation, in either direction, between a gold site and a candidate
    # site -- read off the BASE arm, so it describes the code both patches
    # started from rather than either patch's rewrite of it.
    found: list[tuple[str, str, FactKind, str, str, dict]] = []
    for fact in relations:
        if fact.object is None:
            continue
        subject, obj = fact.subject.qname, fact.object.qname
        for a, b in (("gold", "candidate"), ("candidate", "gold")):
            if subject in changed[a] and obj in changed[b] and subject != obj:
                found.append((a, b, fact.kind, subject, obj, dict(fact.attrs)))
                break

    # Rendered, never summarised. Every token on a row comes from the fact:
    # the arm names from which changed-symbol set each end belongs to, the
    # relation from `kind.value`, the endpoints from the qnames, the trailing
    # bracket from `attrs`. No sentence is selected, so a fact kind added to
    # the schema later prints here without this function being touched.
    #
    # An earlier version ended with a verdict -- "the candidate fixed the
    # CALLEE of the symbol gold fixed" -- chosen from three fixed sentences by
    # a rule over the call edges. It was accurate on the instances it had been
    # read against, and it was an interpretation living in the evidence layer,
    # which is Stage 6's job. The rows below already state the direction; a
    # sentence restating it only adds a claim that has to hold for every
    # instance this code will ever run on.
    print(f"   relations in base between the two arms' changed symbols: {len(found)}")
    order = {kind: i for i, kind in enumerate(RELATION_ORDER)}
    for arm, other, kind, subject, obj, attrs in sorted(
        found, key=lambda row: (order.get(row[2], 99), row[3], row[4])
    ):
        detail = ", ".join(f"{k}={v}" for k, v in sorted(attrs.items())
                           if k != "calldirection")
        print(f"       {arm}:{subject.rsplit('.', 1)[-1]}"
              f"  --{kind.value}-->  {other}:{obj.rsplit('.', 1)[-1]}"
              + (f"  [{detail}]" if detail else ""))

    print("\n   direct callers in base:")
    for arm in ("gold", "candidate"):
        for qname in sorted(changed[arm]):
            inbound = sorted({
                f.object.qname for f in relations
                if f.kind is FactKind.STATICALLY_REACHABLE_FROM
                and f.subject.qname == qname and f.object
            })
            direct = sorted({
                f.subject.qname for f in relations
                if f.kind is FactKind.CALLS and f.object and f.object.qname == qname
                and f.attrs.get("in_test_file") != "true"
            })
            print(f"       {arm:<10} {qname.rsplit('.', 1)[-1]:<24} "
                  f"{_caller_counts_text(facts['base'], qname, direct, inbound)}")
            for caller in direct[:6]:
                print(f"           <- {caller}")
    print(f"\n   -> {out}")
    return 0


def _body_hashes(facts: FactSet) -> dict[tuple[str, str, int], str]:
    """Compatibility helper whose key no longer collapses duplicate qnames."""
    hashes: dict[tuple[str, str, int], str] = {}
    for fact in facts.of_kind(FactKind.DEFINES):
        role = fact.attrs.get("definition_role", fact.attrs.get("symbol_type", ""))
        try:
            occurrence = int(fact.attrs.get("definition_occurrence", "0"))
        except ValueError:
            occurrence = 0
        semantic = (
            fact.attrs.get("semantic_direct_body_hash")
            if fact.attrs.get("definition_kind") == "class"
            else fact.attrs.get("semantic_body_hash")
        ) or ""
        hashes[(fact.subject.qname, role, occurrence)] = semantic
    return hashes


def _spans_from(facts: FactSet) -> tuple[dict, dict]:
    """Rebuild span and module maps from cached facts."""
    spans: dict[str, list[tuple[str, int, int]]] = {}
    modules: dict[str, str] = {}
    for fact in facts.of_kind(FactKind.DEFINES):
        span = fact.subject.span
        if not span:
            continue
        spans.setdefault(span.file, []).append(
            (fact.subject.qname, span.start_line, span.end_line))
        depth = fact.subject.qname.count(".")
        current = modules.get(span.file, "")
        if not current or depth < current.count(".") + 1:
            modules[span.file] = fact.subject.qname.rsplit(".", 1)[0]
    return spans, modules


def _detail(fact) -> str:
    """The one attribute worth seeing inline for each fact kind.

    A bare `+ branches_on where.<lambda#1>` tells you a branch appeared but
    not what it tests -- which is the whole point of the row.
    """
    attrs = fact.attrs
    if fact.kind is FactKind.DOCUMENTS:
        return f'  [{attrs.get("status", "")}] "{attrs.get("text", "")[:70]}"'
    if fact.kind is FactKind.BRANCHES_ON:
        keyword = attrs.get("keyword", "if")
        return f'  {keyword} {attrs.get("condition", "")[:70]}'
    if fact.kind is FactKind.RAISES:
        return f'  {attrs.get("exception", "")}'
    if fact.kind is FactKind.CATCHES:
        return f'  {attrs.get("caught", "")}'
    if fact.kind is FactKind.DEFINES:
        return f'  ({attrs.get("symbol_type", "")})' if attrs.get("symbol_type") else ""
    # Relational kinds: the object IS the row. A bare "+ calls <caller>" says
    # a call appeared and not what it calls, which is the whole content.
    if fact.object is not None:
        extra = ",".join(f"{k}={v}" for k, v in sorted(attrs.items())
                         if k not in ("in_test_file",))
        tail = f"  [{extra}]" if extra else ""
        marker = "  (test)" if attrs.get("in_test_file") == "true" else ""
        return f'  -> {fact.object.qname}{tail}{marker}'
    return ""


def cmd_diff(args) -> int:
    """Compare base against gold and against candidate."""
    out = output_dir(args.instance_id, args.outputs)
    try:
        structural = {a: FactSet.read(out / a / "libcst_facts.json") for a in ARMS}
    except FileNotFoundError:
        raise SystemExit(f"run: python -m static_analysis.cli extract {args.instance_id}")

    gaps = {}
    for arm in ARMS:
        collected = []
        for name in ("libcst_gaps.json", "codeql_gaps.json"):
            path = out / arm / name
            if path.exists():
                collected.extend(GapIndex.from_json(path.read_text()))
        gaps[arm] = GapIndex(collected)

    # file-level facts fold into the same comparison
    # Structural facts fold into the comparison. DOCUMENTS do not: base never
    # gets a comment pass, so every document would surface as "+ added"
    # regardless of its real status. They are evidence about one arm, not a
    # difference between two, and are reported in their own section below.
    documents: dict[str, FactSet] = {}
    for arm in ("gold", "candidate"):
        extra = out / arm / "patch_facts.json"
        doc_path = out / arm / "documents.json"
        meta_path = out / arm / "meta.json"
        if doc_path.exists() and meta_path.exists():
            if doc_path.stat().st_mtime < meta_path.stat().st_mtime - 1:
                print(f"   WARNING {arm}/documents.json is older than the facts "
                      f"-- re-run extract --force", file=sys.stderr)
        documents[arm] = FactSet.read(doc_path) if doc_path.exists() else FactSet()

    print(f"== {args.instance_id}\n")
    deltas = {}
    for arm in ("gold", "candidate"):
        base_facts = list(structural["base"])
        arm_facts = list(structural[arm])
        base_relational = out / arm / "base_codeql_facts.json"
        arm_relational = out / arm / "codeql_facts.json"
        if base_relational.exists():
            base_facts.extend(FactSet.read(base_relational))
        elif (out / "base" / "codeql_facts.json").exists():
            # Backwards compatibility with output produced before Stage 0.
            base_facts.extend(FactSet.read(out / "base" / "codeql_facts.json"))
        if arm_relational.exists():
            arm_facts.extend(FactSet.read(arm_relational))
        extra = out / arm / "patch_facts.json"
        if extra.exists():
            arm_facts.extend(FactSet.read(extra))
        result = delta(FactSet(base_facts), FactSet(arm_facts), gaps[arm])
        deltas[arm] = result
        result.write(out / arm / "delta.json")
        print(f"   delta_{arm:<10} {result.summary()}"
              f"    (+added -removed ~modified ?indeterminate)")

    print()
    for arm in ("gold", "candidate"):
        result = deltas[arm]
        print(f"   {arm}:")
        for fact in result.added[:args.limit]:
            print(f"       + {fact.kind.value:<12} {fact.subject.qname}{_detail(fact)}")
        for fact in result.removed[:args.limit]:
            print(f"       - {fact.kind.value:<12} {fact.subject.qname}{_detail(fact)}")
        for change in result.modified[:args.limit]:
            changed_attrs = change.changed_attrs()
            target = (f" -> {change.before.object.qname}"
                      if change.before.object else "")
            # One changed attribute with short values is worth printing in
            # full: `origin: Call:Table -> Attribute:db_table` says what moved,
            # where `[origin]` only says that something did. Two or more, or
            # long values, stay as key names -- that is the `defines` case,
            # whose attributes are two 16-character hashes that tell a reader
            # nothing.
            if len(changed_attrs) == 1:
                key, (before, after) = next(iter(changed_attrs.items()))
                if len(before) <= 30 and len(after) <= 30:
                    detail = f"  {key}: {before or '-'} -> {after or '-'}"
                else:
                    detail = f"  [{key}]"
            else:
                detail = f"  [{','.join(changed_attrs)}]"
            print(f"       ~ {change.before.kind.value:<12} "
                  f"{change.before.subject.qname}{target}{detail}")
        for item in result.indeterminate[:args.limit]:
            print(f"       ? {item.fact.kind.value:<12} {item.fact.subject.qname}"
                  f"  ({item.severity})")
        if len(result) > args.limit:
            print(f"       ... {len(result) - args.limit} more, see delta.json")
        print()

    # A class's body contains its methods, so a method change also changes the
    # class. Compare INNERMOST symbols or every instance looks like an overlap.
    def innermost(symbols: set[str]) -> set[str]:
        return {q for q in symbols
                if not any(other != q and other.startswith(q + ".")
                           for other in symbols)}

    leaf_gold = innermost(deltas["gold"].subjects())
    leaf_cand = innermost(deltas["candidate"].subjects())
    # ---- stated reasoning, per arm (evidence, not a delta) ---------------
    if any(len(d) for d in documents.values()):
        print("   stated reasoning (comments and docstrings the patch wrote):")
        for arm in ("gold", "candidate"):
            entries = list(documents[arm])
            if not entries:
                print(f"       {arm}: none")
                continue
            print(f"       {arm}:")
            for doc in entries:
                print(f"           [{doc.attrs.get('status','')}] "
                      f"{doc.subject.qname.rsplit('.', 1)[-1]}: "
                      f"\"{doc.attrs.get('text','')[:78]}\"")
        print()

    shared = leaf_gold & leaf_cand
    print(f"   innermost symbols -- gold {len(leaf_gold)}, "
          f"candidate {len(leaf_cand)}, both {len(shared)}")
    if not shared:
        print("   -> DISJOINT: the two patches say nothing about the same symbol.")
    else:
        for qname in sorted(shared):
            print(f"       both: {qname}")
    print(f"\n   -> {out}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="static_analysis", description=__doc__)
    parser.add_argument("--work", default="work", type=Path)
    parser.add_argument("--outputs", default="outputs", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("extract", help="run the analysers on prepared arms")
    p.add_argument("instance_id")
    p.add_argument("--arm", choices=[*ARMS, "all"], default="all")
    p.add_argument("--force", action="store_true", help="ignore the cache")
    p.add_argument("--pre-existing", action="store_true", dest="pre_existing",
                   help="also collect comments the patch did not write")
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser("diff", help="compare base against gold and candidate")
    p.add_argument("instance_id")
    p.add_argument("--limit", type=int, default=12, help="rows to print per arm")
    p.set_defaults(func=cmd_diff)

    p = sub.add_parser("changed", help="which symbols did each patch change")
    p.add_argument("instance_id")
    p.set_defaults(func=cmd_changed)

    p = sub.add_parser("relations", help="how gold's site and candidate's site relate")
    p.add_argument("instance_id")
    p.set_defaults(func=cmd_relations)

    p = sub.add_parser("relate", help="run the seeded CodeQL queries over each arm")
    p.add_argument("instance_id")
    p.add_argument("--cache", default="cache", type=Path)
    p.add_argument("--codeql", default=None, help="path to the codeql binary")
    p.set_defaults(func=cmd_relate)

    # run / report / logs: the whole static pipeline for an instance with a
    # saved log.  Defined once in scope_analysis.cli (imported here, not at
    # module level, to avoid an import cycle) so both entry points match.
    from scope_analysis.cli import add_log_dir_option, add_stage0_commands
    add_log_dir_option(parser)
    add_stage0_commands(sub)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
