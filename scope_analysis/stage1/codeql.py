"""Issue-seeded CodeQL on the BASE tree (optional Stage 1 retrieval signal).

Seeds are the strongest issue-derived candidates -- never patch edit sites.
Evidence is written to outputs/scope/<id>/issue_base/, never next to the
patch-seeded files under outputs/static/<id>/.  The CodeQL database is the
base tree's, which does not depend on any patch.
"""

from __future__ import annotations

import json
from pathlib import Path

from static_analysis.changes import seed_spans
from static_analysis.factset import FactSet, GapIndex
from static_analysis.schema import FactKind

QUERIES = ("selfcheck", "calls", "reachable")


def make_provider(*, base_root: Path, facts: FactSet, profile, out_dir: Path,
                  cache: Path = Path("cache"), binary: str | None = None):
    def provider(seeds):
        from static_analysis.extractors.codeql import CodeQLExtractor, SpanIndex, find_codeql
        from static_analysis.normalize import normalise
        folder = Path(out_dir) / "issue_base"
        folder.mkdir(parents=True, exist_ok=True)
        seed_ids = {s.stable_id for s in seeds}
        from static_analysis.changes import definition_key
        seed_facts = [f for f in facts if f.kind is FactKind.DEFINES
                      and definition_key(f).stable_id in seed_ids]
        spans = seed_spans(seed_facts, facts)
        meta = {"seeds": sorted(s.qname for s in seeds), "seed_spans": [list(x) for x in spans],
                "origin": "issue-derived Stage 1 retrieval candidates"}
        resolved = find_codeql(binary)
        if not resolved or (("/" in resolved) and not Path(resolved).exists()):
            meta["status"] = "unavailable"
            meta["reason"] = f"no codeql CLI at {binary}" if binary else "the codeql CLI is not on PATH"
            _write(folder / "codeql_meta.json", meta)
            return [], "unavailable"
        index = SpanIndex.from_facts(facts, profile.package_roots)
        extractor = CodeQLExtractor(span_index=index, seed_qnames=meta["seeds"],
                                    seed_spans=spans, cache_dir=cache, binary=binary,
                                    kinds=[q for q in QUERIES if q != "selfcheck"])
        try:
            result = extractor.run(base_root, profile)
        except Exception as exc:          # noqa: BLE001 -- optional signal, never fatal
            meta.update({"status": "error", "reason": f"{type(exc).__name__}: {exc}"[:300]})
            _write(folder / "codeql_meta.json", meta)
            return [], "error"
        found = FactSet(normalise(result.facts, base_root))
        found.write(folder / "codeql_facts.json")
        (folder / "codeql_gaps.json").write_text(GapIndex(result.gaps).to_json(), encoding="utf-8")
        blanket = [g for g in result.gaps if g.scope == "." and g.severity == "absent"]
        meta.update({"status": "unavailable" if blanket else "available",
                     "tool_version": extractor.version, "facts": len(found),
                     "reason": blanket[0].reason if blanket else ""})
        _write(folder / "codeql_meta.json", meta)
        if blanket:
            return [], "unavailable"
        seed_names = set(meta["seeds"])
        rows = []
        for fact in found:
            if fact.kind is FactKind.CALLS and fact.object is not None:
                direction = fact.attrs.get("calldirection")
                if direction == "inbound" and fact.object.qname in seed_names:
                    rows.append((fact.subject.qname, "caller", fact.object.qname, 1))
                elif direction == "outbound" and fact.subject.qname in seed_names:
                    rows.append((fact.object.qname, "callee", fact.subject.qname, 1))
            elif fact.kind is FactKind.STATICALLY_REACHABLE_FROM and fact.object is not None:
                distance = int(fact.attrs.get("distance", "1") or 1)
                if distance <= 2:
                    rows.append((fact.object.qname, "upstream", fact.subject.qname, distance))
        rows = sorted(set(rows), key=lambda r: ({"caller": 0, "callee": 1, "upstream": 2}[r[1]],
                                                r[3], r[0], r[2]))
        return rows, "available"
    return provider


def _write(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
