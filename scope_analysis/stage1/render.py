"""Plain-text views of Stage 1 outputs, in the style of the static logs."""

from __future__ import annotations

from .schema import ExpectedScope, IssueSpec, Retrieval


def render_retrieval(retrieval: Retrieval, top: int = 20, firewall=None,
                     verification=None) -> str:
    s = retrieval.stats
    out = [f"== {retrieval.instance_id}   stage 1 retrieval   ({retrieval.repo})"]
    if verification:
        out.append(f"   base        {verification['status']}  {verification.get('head') or ''}")
    if firewall is not None:
        report = firewall.report()
        out.append(f"   firewall    ok   {len(report['files_accessed'])} project files read, "
                   f"{len(report['subprocesses'])} subprocesses")
    out.append(f"   identifiers {s['identifiers']} ({s['strong_identifiers']} strong)   "
               f"resolved {s['identifiers_resolved']}, ambiguous {s['identifiers_ambiguous']}, "
               f"unresolved {s['identifiers_unresolved']}")
    if retrieval.aliases:
        out.append("   aliases     " + ", ".join(f"{k}={v}" for k, v in retrieval.aliases.items()))
    for ident in retrieval.identifiers:
        if ident.strength != "strong" and ident.resolution != "resolved":
            continue
        out.append(f"       {ident.resolution:<10} {ident.text:<40} {','.join(ident.kinds):<28} "
                   f"{len(ident.matches)} def(s)"
                   + (f", {ident.literal_hits} text hit(s)" if ident.literal_hits else ""))
    out.append(f"   codeql      {retrieval.codeql_status} (issue-seeded, base tree)")
    out.append(f"   candidates  {s['candidates_kept']} kept of {s['candidates_considered']} "
               f"considered   ({s['excerpt_chars']} chars of source)")
    for cand in retrieval.candidates[:top]:
        signals = ", ".join(sorted({r.signal for r in cand.reasons}))
        out.append(f"       {cand.score:>5.1f}  {cand.qname:<60} {cand.role:<16} {signals}")
    if len(retrieval.candidates) > top:
        out.append(f"       ... {len(retrieval.candidates) - top} more (--top to show)")
    return "\n".join(out)


def render_issue_spec(spec: IssueSpec, reused: bool = False) -> str:
    p = spec.provenance
    out = [f"== {spec.instance_id}   stage 1 issue specification"
           + ("   (frozen, reused)" if reused else ""),
           f"   model       {p.model}   prompt {p.prompt_version}"
           + (f"   reasoning {p.reasoning_effort}" if p.reasoning_effort else "")
           + ("   cached" if p.cached else "") + ("   repaired" if p.repaired else ""),
           f"   quotes      {p.quotes_checked} checked, {p.quotes_rejected} not verbatim",
           f"   summary     {spec.summary}"]
    labels = [("observed_failures", "observed"), ("requirements", "requires"),
              ("triggers", "trigger"), ("expected_outcomes", "expected"),
              ("preservation_requirements", "preserve"), ("exclusions", "excludes"),
              ("examples", "example")]
    for field, label in labels:
        for index, item in enumerate(getattr(spec, field)):
            tag = "" if item.explicitness == "explicit" else " [inferred]"
            out.append(f"   {label if index == 0 else '':<11} {item.id:<7} {item.statement}{tag}")
            for quote in item.evidence_quotes[:2]:
                out.append(f"   {'':<11} {'':<7}   \"{quote[:100]}\"")
            if item.inference_basis:
                out.append(f"   {'':<11} {'':<7}   because: {item.inference_basis[:120]}")
    for index, comp in enumerate(spec.named_components):
        out.append(f"   {'named' if index == 0 else '':<11} {comp.kind:<10} {comp.text}")
    for index, amb in enumerate(spec.ambiguities):
        out.append(f"   {'ambiguous' if index == 0 else '':<11} {amb.id:<7} {amb.question}")
    for index, rej in enumerate(spec.rejected):
        out.append(f"   {'rejected' if index == 0 else '':<11} {rej.section}: "
                   f"{'; '.join(rej.reasons)[:140]}")
    return "\n".join(out)


def render_expected_scope(scope: ExpectedScope, reused_grounding: bool = False) -> str:
    c = scope.coverage
    out = [f"== {scope.instance_id}   stage 1 expected scope"
           + ("   (grounding reused)" if reused_grounding else ""),
           f"   summary     {scope.summary}"]
    for label, items in (("requires", scope.required_behaviors),
                         ("trigger", scope.trigger_conditions),
                         ("preserve", scope.preservation_requirements),
                         ("observed", scope.observed_failures)):
        for index, item in enumerate(items):
            tag = "" if item.explicitness == "explicit" else " [inferred]"
            out.append(f"   {label if index == 0 else '':<11} {item.id:<7} {item.statement}{tag}")
    for index, named in enumerate(scope.named_symbols):
        out.append(f"   {'named' if index == 0 else '':<11} "
                   f"{_label(named.qname, named.definition_role)}   ({named.text})")
    for label, entries in (("implement", scope.likely_implementation_locations),
                           ("supporting", scope.allowed_supporting_scope),
                           ("entry point", scope.required_surfaces),
                           ("protected", scope.protected_scope),
                           ("symptom", scope.symptom_sites)):
        for index, entry in enumerate(entries):
            name = _label(entry.qname, entry.definition_role) + (" *" if entry.named_in_issue else "")
            out.append(f"   {label if index == 0 else '':<11} {entry.confidence:<9} {name:<58} "
                       f"{','.join(entry.item_ids):<16} {','.join(entry.relationships)}")
            out.append(f"   {'':<11} {'':<9}   {entry.reasons[0][:120] if entry.reasons else ''}")
    for index, cond in enumerate(scope.conditional_changes):
        out.append(f"   {'conditional' if index == 0 else '':<11} "
                   f"{_label(cond.qname, cond.definition_role)}: {cond.note}")
    if any(e.named_in_issue for group in (scope.likely_implementation_locations,
                                          scope.allowed_supporting_scope, scope.required_surfaces,
                                          scope.protected_scope, scope.symptom_sites)
           for e in group):
        out.append(f"   {'':<11} (* = the issue names this symbol)")
    for index, alt in enumerate(scope.alternative_implementation_locations):
        options = " | ".join(f"{chr(65 + i)}) {o.label}: "
                             + ", ".join(sid.split('|')[2].rsplit('.', 1)[-1] for sid in o.stable_ids)
                             for i, o in enumerate(alt.options))
        out.append(f"   {'alternatives' if index == 0 else '':<11} {alt.item_id:<7} {options}")
    for index, item in enumerate(scope.unresolved_requirements):
        out.append(f"   {'unresolved' if index == 0 else '':<11} {item['item_id']:<7} {item['reason']}")
    for index, amb in enumerate(scope.ambiguities):
        out.append(f"   {'ambiguous' if index == 0 else '':<11} {amb.id:<7} {amb.question}")
    out.append(f"   coverage    {c['items_grounded']}/{c['items']} items grounded, "
               f"{c['mappings']} mappings {c['mappings_by_confidence']}, "
               f"{c['candidates_used']}/{c['candidates_available']} candidates used, "
               f"rejected spec {c['spec_items_rejected']} / grounding {c['grounding_items_rejected']}")
    return "\n".join(out)


def _label(qname: str, role: str) -> str:
    """`QuerySet.query (setter)` -- getter and setter share a qualified name."""
    if role.startswith("property_"):
        return f"{qname} ({role.split('_', 1)[1]})"
    return qname
