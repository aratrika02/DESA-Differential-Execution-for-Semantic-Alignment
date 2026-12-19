"""Plain-text view of Stage 3: placements, coverage, extra scope, verdicts."""

from __future__ import annotations

from .packet import _named
from .summary import IN_SCOPE


def render_alignment(result: dict) -> str:
    a = result["alignment"]
    issue = result["issue"]
    rule = a["rule"]
    out = [f"== {a['instance_id']}   stage 3 scope alignment",
           f"   issue       {len(issue['requirements'])} requirements, {len(issue['triggers'])} "
           f"triggers, {len(issue['preservation'])} must-stay-the-same, "
           f"{len(issue['locations'])} locations"]
    for arm in ("gold", "candidate"):
        patch = result["patches"][arm]
        out.append(f"   {arm}")
        for edit in patch["edits"]:
            name = (_named(edit["qname"], edit["definition_role"]) if edit["kind"] == "definition"
                    else f"{edit['file']} (file level)")
            place = edit["placement"] + (f" {edit['location']}" if edit.get("location") else "")
            out.append(f"     {edit['id']:<4} {name:<46} {place:<30} {edit['change_condition'] or ''}")
            if edit["placement"] not in IN_SCOPE:
                for link in edit["links"][:2]:
                    target = link.get("location") or link.get("edit") or ""
                    out.append(f"          link {link['type']} {target} ({link['confidence']})")
        cov = rule["coverage"][arm]
        out.append(f"     coverage  {sum(cov.values())}/{len(cov)}   "
                   + " ".join(f"{k}{'+' if v else '-'}" for k, v in cov.items()))
        extra = rule["extra_scope"][arm]
        out.append(f"     extra     {rule['extra_score'][arm]}" + ("" if extra else "  (none)"))
        for item in extra:
            out.append(f"          {item['weight']:<4} {item['edit']} {_short(item['qname'])}: {item['why']}")
    out.append(f"   rule        {rule['verdict']}" + (f" ({rule['margin']})" if rule.get("margin") else "")
               + f"   {rule['reason']}")
    judged = a.get("judge")
    if judged:
        for run in judged["runs"]:
            r = run["result"]
            status = "valid" if run["valid"] else "INVALID: " + "; ".join(run["errors"])[:120]
            if run.get("first_errors"):
                status += f", first answer failed {len(run['first_errors'])} check(s)"
            score = run.get("score_for_gold")
            out.append(f"   judge       A={run['order']['A']:<9} B={run['order']['B']:<9} "
                       f"{r.get('verdict')} ({r.get('margin')})   score "
                       f"{'-' if score is None else f'{score:+d}'}"
                       f"   [{status}{', repaired' if run['repaired'] else ''}"
                       f"{', retried' if run.get('retried') else ''}"
                       f"{', cached' if run['cached'] else ''}]")
            for reason in r.get("reasons", [])[:3]:
                out.append(f"                 - {reason['text'][:130]}  {','.join(reason['ids'])}")
        adj = judged.get("adjudication")
        if adj:
            r = adj["result"]
            score = adj.get("score_for_gold")
            status = "valid" if adj["valid"] else "INVALID: " + "; ".join(adj["errors"])[:120]
            out.append(f"   third call  A={adj['order']['A']:<9} B={adj['order']['B']:<9} "
                       f"{r.get('verdict')} ({r.get('margin')})   score "
                       f"{'-' if score is None else f'{score:+d}'}   [{status}"
                       f"{', cached' if adj['cached'] else ''}]")
            for reason in r.get("reasons", [])[:3]:
                out.append(f"                 - {reason['text'][:130]}  {','.join(reason['ids'])}")
        out.append(f"   judge       {judged['verdict']}   ({judged['agreement']}: {judged['reason']})"
                   f"   model {judged['model']}")
    out.append(f"   VERDICT     {a['verdict']}   (from {a['verdict_source']}"
               + (f"; rule {'agrees' if a['judge_agrees_with_rule'] else 'differs'}"
                  if a["judge_agrees_with_rule"] is not None else "") + ")")
    return "\n".join(out)


def _short(qname: str | None) -> str:
    return ".".join((qname or "?").split(".")[-2:])
