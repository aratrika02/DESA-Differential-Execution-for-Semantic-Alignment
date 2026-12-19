"""Stage 3C: the LLM judge.

The judge sees the issue scope and two anonymous patch scopes and returns one
of three verdicts with a margin.  It is asked twice, with the patches in both
orders.  Each answer becomes a score from gold's side (gold clear +2, gold
slight +1, both_aligned 0, candidate slight -1, candidate clear -2) and the two
scores are averaged, so a position bias cancels out instead of forcing a tie.
Any lean decides: an average above 0 -> gold_more_aligned, below 0 ->
candidate_more_aligned, exactly 0 -> both_aligned; the margin is `clear` at
+-1.5 or more and `slight` otherwise (e.g. +1/+1, or +1/0).  A real split -- one ordering clearly for one patch,
the other leaning to the other patch -- is flagged and settled by a third
call that sees both earlier reviews and checks them against the evidence.
An answer that fails validation (after one repair round) is asked once more
from scratch; if it still fails, the other ordering decides alone.
"""

from __future__ import annotations

import json
import re
from hashlib import sha256
from typing import Callable

from ..stage1.llm import LLMSettings, complete
from .packet import (issue_ids, patch_ids, render_issue, render_locations_changed,
                     render_patch)

JUDGE_VERSION = "stage3-scope-judge-v6"
ADJUDICATOR_VERSION = "stage3-scope-adjudicator-v1"
CLEAR_AT = 1.5        # average score for a `clear` margin; any non-zero lean wins
SCORING_VERSION = "any-lean-wins-v2"   # how scores become a verdict (answers unchanged)
VERDICTS = {"A_more_aligned", "B_more_aligned", "both_aligned"}
MARGINS = {"clear", "slight"}
COVERAGE = {"covered", "at_alternative", "partial", "not_observed"}
ORDERS = (("gold", "candidate"), ("candidate", "gold"))

JUDGE_SYSTEM = """\
You compare how well two patches line up with the SCOPE of a software issue.

You are given:
  1. ISSUE SCOPE -- what the issue asks for, derived from the issue text and the
     code before any fix: requirements, triggers (the situation in which the
     problem occurs), behaviour that must stay the same, the code locations
     where the behaviour lives (with roles), alternative locations where a
     fix could equally be made, and open questions.
  2. PATCH A SCOPE and PATCH B SCOPE -- what each patch changed: its edits, where
     each edit sits relative to the issue scope, under which conditions each
     change applies, contract changes, shared state it changes, how far its
     changes reach, and what could not be determined.

You do not know which patch, if either, is the reference fix. Do not guess.
Neither patch is correct by definition. Judge each against the ISSUE SCOPE.

What "scope" means here -- judge ONLY this:
  - Coverage is about LOCATION, not correctness. A requirement is covered when
    the patch edits where that requirement lives: a listed location serving
    it, a listed alternative for it, or code that calls or is called by such a
    location. Each patch block lists which of its edits reach which REQ item.
    Score coverage on REQ items only. Expected outcomes (OUT items) describe
    what the requirements achieve; they are often listed where an outcome
    becomes visible rather than where it is produced, so they are context and
    are not scored.
    Do NOT judge whether the patch's result is right or complete for that
    requirement (e.g. which type it returns): that is a question of intent,
    judged elsewhere.
  - Extra scope: does the patch change things the issue does not ask for --
      extra locations not connected to the issue,
      extra shared state (new or changed attributes that other code uses),
      extra callers or public surfaces affected,
      new cases handled beyond the issue's trigger,
      behaviour that must stay the same being changed beyond the trigger.
    When deciding whether a new condition matches a trigger, follow the data:
    a check can serve the trigger indirectly (e.g. after unwrapping a value
    the trigger produces).

What is NOT scope -- do not use it:
  - HOW a change computes its result at the same location (a different but
    possibly equivalent expression). That is a question of intent, judged
    elsewhere.
  - Code style, comments, the size of the diff, or the number of files alone.
  - Whether the patch is a good or correct fix.

Rules:
  - A new helper FUNCTION is in scope if the code that uses it is in scope.
    This applies to functions only, not to state.
  - New attributes added to an existing class (new shared state) are always
    extra scope, even when in-scope edits read or write them: list them under
    extra_scope. Reach (callers, users) makes them more serious.
  - An edit placed "weakly linked to the issue" is not extra scope: the issue
    scope probably missed that location.
  - A fix at a listed alternative location covers the requirement.
  - Evidence marked weak must not decide the verdict.
  - Reach (callers, users) makes an extra-scope item more serious; it is
    never extra scope by itself.
  - "uses issue names" means the edit's own changed code mentions a name the
    requirements or triggers use (an option, function or attribute). Look at
    what the edit does with that name. If it handles that name to make a
    requirement work, it is supporting scope, not extra scope -- even when it
    also handles neighbouring cases the same way as before. List as extra
    only the part that goes beyond the issue (e.g. an added deprecation, an
    unrelated cleanup, a changed default). A mention alone, without handling
    the name, is not evidence either way.
  - An edit that only wires a new supporting function into its callers
    ("calls_new_code") has the same scope as that function.

Decide in this order:
  1. Coverage: if one patch covers (by location) a REQ item the other does not
     cover at all, that patch is more aligned.
  2. Otherwise compare extra scope: the patch with clearly less extra scope is
     more aligned. Weigh items by how far they reach and whether they touch
     behaviour that must stay the same.
  3. Otherwise, or if the difference is small: both_aligned. This includes
     patches that change the same set of locations (see LOCATIONS CHANGED)
     and differ only in HOW they compute the result there: their scope is the
     same. If one patch changes locations the other does not, the difference
     is NOT only "how" -- compare their extra scope (step 2).
  If both patches' main edits lie outside the listed locations, the issue
  scope is a weak reference: still compare what you can (extra scope, reach,
  changes beyond the trigger), and say both_aligned if that does not clearly
  separate them.

extra_scope lists ONLY changes beyond what the issue asks for. Never list an
edit there that you consider in scope or matching a trigger.

Verdicts:
  A_more_aligned   A's scope matches the issue clearly more closely than B's
  B_more_aligned   B's scope matches the issue clearly more closely than A's
  both_aligned     they match about equally well, or the difference is small,
                   or they change the same set of locations and differ only in HOW

Every reason and every extra-scope item must cite IDs that appear in the input
(e.g. REQ-1, TRIG-1, PRES-1, L2, A.E2, B.S1). Answers citing unknown IDs are
rejected.

Return one JSON object and nothing else."""

SCHEMA = {
    "coverage": {"A": {"<REQ id>": "covered|at_alternative|partial|not_observed"},
                 "B": {"<REQ id>": "covered|at_alternative|partial|not_observed"}},
    "extra_scope": {"A": [{"item": "short description", "ids": ["A.E3"]}],
                    "B": [{"item": "short description", "ids": ["B.S1"]}]},
    "verdict": "A_more_aligned|B_more_aligned|both_aligned",
    "margin": "clear|slight",
    "reasons": [{"text": "one sentence", "ids": ["REQ-1", "B.E4"]}],
}


def judge_prompt(issue: dict, a: dict, b: dict) -> str:
    return "\n\n".join([render_issue(issue), render_locations_changed(a, b),
                        render_patch(a, "A"), render_patch(b, "B"),
                        "Return JSON with exactly these keys:\n" + json.dumps(SCHEMA, indent=2)])


def scored_requirements(issue: dict) -> list[str]:
    """REQ items (OUT items are context); all items if an issue has no REQ."""
    reqs = [r["id"] for r in issue["requirements"] if r["id"].startswith("REQ-")]
    return reqs or [r["id"] for r in issue["requirements"]]


def validate(raw: dict, issue: dict, a: dict, b: dict) -> tuple[dict, list[str]]:
    errors: list[str] = []
    known = issue_ids(issue) | patch_ids(a, "A") | patch_ids(b, "B")
    requirements = scored_requirements(issue)
    verdict = raw.get("verdict")
    if verdict not in VERDICTS:
        errors.append(f"verdict {verdict!r} must be one of {sorted(VERDICTS)}")
    margin = raw.get("margin")
    if verdict in {"A_more_aligned", "B_more_aligned"} and margin not in MARGINS:
        errors.append(f"margin {margin!r} must be clear or slight")
    coverage = raw.get("coverage") if isinstance(raw.get("coverage"), dict) else {}
    clean_cov = {}
    for side in ("A", "B"):
        given = coverage.get(side) if isinstance(coverage.get(side), dict) else {}
        unknown = sorted(set(given) - set(requirements))
        if unknown:
            errors.append(f"coverage.{side} names unknown requirements {unknown}")
        missing = [r for r in requirements if r not in given]
        if missing:
            errors.append(f"coverage.{side} is missing {missing}")
        bad = {k: v for k, v in given.items() if k in requirements and v not in COVERAGE}
        if bad:
            errors.append(f"coverage.{side} has invalid statuses {bad}")
        clean_cov[side] = {r: given.get(r, "not_assessed") for r in requirements}
    extra = raw.get("extra_scope") if isinstance(raw.get("extra_scope"), dict) else {}
    clean_extra = {}
    for side in ("A", "B"):
        items = extra.get(side) if isinstance(extra.get(side), list) else []
        kept = []
        for item in items:
            ids = item.get("ids", []) if isinstance(item, dict) else []
            unknown = [i for i in ids if i not in known]
            if not ids or unknown:
                errors.append(f"extra_scope.{side} item {str(item)[:80]!r} cites "
                              f"{'no IDs' if not ids else f'unknown IDs {unknown}'}")
                continue
            kept.append({"item": str(item.get("item", "")).strip(), "ids": ids})
        clean_extra[side] = kept
    reasons = []
    for reason in raw.get("reasons", []) or []:
        ids = reason.get("ids", []) if isinstance(reason, dict) else []
        unknown = [i for i in ids if i not in known]
        if not ids or unknown:
            errors.append(f"reason {str(reason)[:80]!r} cites "
                          f"{'no IDs' if not ids else f'unknown IDs {unknown}'}")
            continue
        reasons.append({"text": str(reason.get("text", "")).strip(), "ids": ids})
    if not reasons:
        errors.append("give at least one reason with valid IDs")
    return {"verdict": verdict, "margin": margin, "coverage": clean_cov,
            "extra_scope": clean_extra, "reasons": reasons}, errors


def _parse(text: str):
    from intent_comparison.transport import extract_json
    value = extract_json(text)
    return value if isinstance(value, dict) else None


def judge_once(issue: dict, first: dict, second: dict, settings: LLMSettings,
               transport: Callable | None = None, variant: str = "",
               prompt: str | None = None, version: str = JUDGE_VERSION) -> dict:
    prompt = prompt or judge_prompt(issue, first, second)
    response = complete(prompt, system=JUDGE_SYSTEM, prompt_version=version,
                        settings=settings, transport=transport, variant=variant or None)
    raw = _parse(response.text)
    result, errors = (validate(raw, issue, first, second) if raw is not None
                      else ({}, ["the answer was not a JSON object"]))
    first_errors = list(errors)
    repaired = False
    if errors:
        repair = (prompt + "\n\nYour previous answer was:\n" + response.text
                  + "\n\nIt failed these automatic checks:\n- " + "\n- ".join(errors)
                  + "\n\nReturn the complete corrected JSON object. Cite only IDs that "
                    "appear above.")
        second_response = complete(repair, system=JUDGE_SYSTEM, prompt_version=version,
                                   settings=settings, transport=transport,
                                   variant=f"{variant}-repair-1")
        raw = _parse(second_response.text)
        if raw is not None:
            result, errors = validate(raw, issue, first, second)
            response, repaired = second_response, True
    return {"result": result, "errors": errors, "first_errors": first_errors,
            "valid": not errors, "repaired": repaired,
            "cached": response.cached, "prompt_sha256": response.prompt_sha256,
            "response_sha256": response.response_sha256}


def to_arms(verdict: str | None, order: tuple[str, str]) -> str | None:
    if verdict == "A_more_aligned":
        return f"{order[0]}_more_aligned"
    if verdict == "B_more_aligned":
        return f"{order[1]}_more_aligned"
    return verdict


def score_for_gold(result: dict, order: tuple[str, str]) -> int | None:
    """+2 gold clear, +1 gold slight, 0 both_aligned, -1/-2 for the candidate."""
    verdict, margin = result.get("verdict"), result.get("margin")
    if verdict == "both_aligned":
        return 0
    if verdict not in {"A_more_aligned", "B_more_aligned"}:
        return None
    size = 2 if margin == "clear" else 1
    winner = order[0] if verdict == "A_more_aligned" else order[1]
    return size if winner == "gold" else -size


def verdict_from(score: float) -> str:
    """Any lean decides; only an exact 0 (a tie, or leans that cancel) is
    both_aligned."""
    if score > 0:
        return "gold_more_aligned"
    if score < 0:
        return "candidate_more_aligned"
    return "both_aligned"


def margin_from(score: float) -> str | None:
    if score == 0:
        return None
    return "clear" if abs(score) >= CLEAR_AT else "slight"


_SWAP = re.compile(r"\b(A|B)(?=\.(?:E|S|C|G)\d)|(?<=\bPatch )(A|B)\b|\b(A|B)(?='s\b)"
                   r"|\b(A|B)(?=_more_aligned\b)")


def swap_labels(text: str) -> str:
    """A <-> B in IDs (A.E1), 'Patch A', "A's" and 'A_more_aligned'."""
    return _SWAP.sub(lambda m: "B" if m.group(0) == "A" else "A", text)


def _review_text(number: int, result: dict, swap: bool) -> str:
    fix = swap_labels if swap else (lambda t: t)
    verdict = fix(str(result.get("verdict")))
    lines = [f"REVIEW {number}: verdict {verdict}"
             + (f" ({result.get('margin')})" if verdict != "both_aligned" else "")]
    extra = result.get("extra_scope", {})
    for side in ("A", "B"):
        label = ("B" if side == "A" else "A") if swap else side
        items = extra.get(side, [])
        lines.append(f"  extra scope it listed for {label}:" + ("" if items else " none"))
        lines += [f"    - {fix(i['item'])} [{', '.join(fix(x) for x in i['ids'])}]" for i in items]
    lines.append("  its reasons:")
    lines += [f"    - {fix(r['text'])} [{', '.join(fix(x) for x in r['ids'])}]"
              for r in result.get("reasons", [])]
    return "\n".join(lines)


ADJUDICATION_TASK = """\
Two earlier reviews of these same two patches reached opposite verdicts. Their
labels have been mapped so that A and B mean the same patches as above.

{reviews}

Check each review's claims against the scope evidence above and the rules. A
review is wrong where it cites evidence that does not say what it claims,
lets weak evidence decide, counts supporting scope as extra scope (or the
reverse), or judges HOW a change computes its result instead of its scope.
Decide the verdict yourself from the evidence; do not split the difference
just because the reviews disagree. Cite only IDs that appear in the packet.
Return JSON with exactly the keys given above."""


def adjudicate(issue: dict, summaries: dict, runs: list[dict], settings: LLMSettings,
               transport: Callable | None = None) -> dict:
    """The third call for a real split.  The patch order is fixed per issue by
    a hash (not always gold first), so no arm is systematically shown first."""
    flip = int(sha256(issue.get("summary", "").encode("utf-8")).hexdigest(), 16) % 2
    order = ORDERS[flip]
    reviews = "\n\n".join(
        _review_text(n, run["result"], swap=(run["order"]["A"] != order[0]))
        for n, run in enumerate(runs, 1))
    first, second = summaries[order[0]], summaries[order[1]]
    prompt = judge_prompt(issue, first, second) + "\n\n" + ADJUDICATION_TASK.format(reviews=reviews)
    outcome = judge_once(issue, first, second, settings, transport,
                         variant="adjudication-" + "-".join(order), prompt=prompt,
                         version=ADJUDICATOR_VERSION)
    score = score_for_gold(outcome["result"], order) if outcome["valid"] else None
    return {"order": {"A": order[0], "B": order[1]}, **outcome, "score_for_gold": score,
            "verdict_as_arms": to_arms(outcome["result"].get("verdict"), order)
            if outcome["valid"] else None}


def judge(issue: dict, summaries: dict, settings: LLMSettings,
          transport: Callable | None = None) -> dict:
    runs = []
    for order in ORDERS:
        tag = "-".join(order)
        outcome = judge_once(issue, summaries[order[0]], summaries[order[1]], settings,
                             transport, variant=tag)
        retried = False
        if not outcome["valid"]:                    # one fresh attempt, not the cache
            outcome = judge_once(issue, summaries[order[0]], summaries[order[1]], settings,
                                 transport, variant=f"{tag}-retry")
            retried = True
        result = outcome["result"]
        score = score_for_gold(result, order) if outcome["valid"] else None
        runs.append({"order": {"A": order[0], "B": order[1]}, **outcome, "retried": retried,
                     "score_for_gold": score,
                     "verdict_as_arms": to_arms(result.get("verdict"), order)
                     if outcome["valid"] else None})
    scores = [r["score_for_gold"] for r in runs if r["score_for_gold"] is not None]
    adjudication = None
    margin = None
    if len(scores) == 2:
        s1, s2 = scores
        mean = (s1 + s2) / 2
        if s1 * s2 < 0 and max(abs(s1), abs(s2)) == 2:
            adjudication = adjudicate(issue, summaries, runs, settings, transport)
            settled = adjudication["score_for_gold"]
            if settled is None:
                agreement, verdict = "opposite_unresolved", "both_aligned"
                reason = (f"the orderings split ({s1:+d} vs {s2:+d}) and the third call "
                          "failed validation: no clear difference")
            else:
                agreement, verdict = "opposite_adjudicated", verdict_from(settled)
                margin = margin_from(settled)
                reason = (f"the orderings split ({s1:+d} vs {s2:+d}); a third call that "
                          f"checked both reviews scored {settled:+d}")
        else:
            agreement = ("agree" if s1 == s2 else "opposite_slight" if s1 * s2 < 0
                         else "same_direction")
            verdict = verdict_from(mean)
            margin = margin_from(mean)
            reason = f"scores {s1:+d} and {s2:+d} (average {mean:+.1f})"
    elif len(scores) == 1:
        agreement, verdict = "single_answer", verdict_from(scores[0])
        margin = margin_from(scores[0])
        reason = (f"only one ordering gave a valid answer (score {scores[0]:+d}); "
                  "the other failed validation twice")
    else:
        agreement, verdict = "no_valid_answer", "both_aligned"
        reason = "no ordering gave a valid answer: no clear difference"
    return {"verdict": verdict, "reason": reason, "margin": margin, "agreement": agreement,
            "scores": {"-".join((r["order"]["A"], r["order"]["B"])): r["score_for_gold"]
                       for r in runs},
            "model": settings.model, "reasoning_effort": settings.reasoning_effort,
            "prompt_version": JUDGE_VERSION, "scoring_version": SCORING_VERSION,
            "runs": runs, "adjudication": adjudication}
