"""Variant J: the prompt for the pairwise scope judge.

The judge sees the Stage 3 packet (issue scope, LOCATIONS CHANGED, the two
anonymous patch scopes) plus a UNITS block listed by code, and scores every
unit 0-1 for A and for B.  It never picks a winner; the score is computed in
code (score.py).
"""

from __future__ import annotations

import json

from scope_analysis.stage3.packet import (render_issue, render_locations_changed,
                                          render_patch)

PAIR_VERSION = "scope-pair-v2"
LEVELS = (0.0, 0.25, 0.5, 0.75, 1.0)

PAIR_SYSTEM = """\
You score how well each of two patches stays within the SCOPE of a software
issue, one unit at a time.

You are given:
  1. ISSUE SCOPE -- what the issue asks for, derived from the issue text and the
     code before any fix: requirements, triggers (when the problem occurs),
     behaviour that must stay the same, the code locations where the behaviour
     lives, alternative locations where a fix could equally be made, and open
     questions.
  2. PATCH A SCOPE and PATCH B SCOPE -- what each patch changed: its edits, where
     each edit sits relative to the issue scope, under which conditions each
     change applies, contract changes, shared state it changes, and how far its
     changes reach.
  3. UNITS -- a fixed list of everything to score: every requirement of the
     issue, and every location, attribute and signature that either patch
     changes. Each unit says which of A's and B's IDs touch it.

You do not know which patch, if either, is the reference fix. Neither patch is
correct by definition. Score each patch against the ISSUE SCOPE, not against
the other patch.

Score every unit for A and for B with one of 0, 0.25, 0.5, 0.75, 1.

REQUIREMENT units -- does the patch change code where this requirement's
behaviour is produced?
  1     yes: at a listed location serving it, at a listed alternative, in code
        that calls or is called by such a location, or at a location the issue
        scope did not list but that clearly produces this behaviour (the issue
        scope can miss locations)
  0.5   only part of it (the requirement needs changes in several places and
        the patch makes only some), or the only link is weak
  0     the patch changes nothing where this requirement's behaviour is produced
  This is about LOCATION, not correctness: do not judge whether the patch's
  result is right or complete.

CHANGE, ATTRIBUTE and SIGNATURE units -- does what the patch changes here stay
within what the issue needs?
  1     the patch does not touch this unit; or it changes it as the issue needs:
        a listed location or alternative, a helper or wiring that in-scope code
        uses, or a location the issue scope probably missed (weakly linked, or
        clearly producing a requirement's behaviour)
  0.75  needed for the issue, but the change reaches a little beyond it (e.g.
        also handles a neighbouring case, a small public surface change)
  0.5   extra scope: new shared state (a new attribute on an existing class),
        an existing condition removed so behaviour is widened, a change that
        applies beyond the issue's trigger, or behaviour that must stay the
        same is changed
  0.25  extra scope as for 0.5, with wide reach (many callers or users, public
        behaviour that other code relies on)
  0     unrelated to the issue
  New attributes added to an existing class are extra scope (0.5 or lower)
  even when in-scope code reads or writes them.

Rules:
  - Judge only scope: WHERE a patch changes behaviour and HOW FAR the change
    reaches. Not whether the fix is correct, not code style, comments or the
    size of the diff, and not HOW a change computes its result at the same
    location.
  - A fix at any listed alternative is as good as a fix at another one: two
    patches that fix the same requirement at different alternatives both
    score 1 on it.
  - When deciding whether a condition matches a trigger, follow the data: a
    check can serve the trigger indirectly.
  - Evidence marked weak, or that could not be determined, must not lower a
    score on its own.
  - The same change gets the same score: if A and B change a unit in the same
    way, give them the same score.
  - Score each concern once, on the unit it belongs to: a new attribute on its
    attribute unit, a contract change on its signature unit, a widened or
    beyond-trigger change on the change unit that makes it. Do not lower a
    second unit for the same concern (e.g. the code that writes a new
    attribute, or an existing attribute that a widened change writes).
  - Type annotations alone do not change behaviour and are not extra scope.
  - A unit the patch does not touch scores 1 for that patch, except for
    requirement units.

For every score give a one-sentence reason that cites the IDs it rests on
(e.g. REQ-1, L2, TRIG-1, A.E2, B.S1). Return one JSON object and nothing else."""

SCHEMA = {"units": [{"id": "U1",
                     "A": {"score": "0|0.25|0.5|0.75|1", "reason": "one sentence"},
                     "B": {"score": "0|0.25|0.5|0.75|1", "reason": "one sentence"}}]}


def _refs(ids: list[str], prefix: str) -> str:
    return ", ".join(f"{prefix}.{i}" for i in ids) if ids else "not touched"


def render_units(units: list[dict], order: tuple[str, str]) -> str:
    """order = (arm shown as A, arm shown as B)."""
    out = ["UNITS (score every one, for A and for B)"]
    for unit in units:
        a, b = (_refs(unit["refs"][arm], side) for arm, side in zip(order, "AB"))
        if unit["kind"] == "requirement":
            head = f"{unit['key']}: {unit['label']}"
            out.append(f"  {unit['id']}  requirement  {head}")
            out.append(f"        A reaches it by location with: {a if a != 'not touched' else 'none'}")
            out.append(f"        B reaches it by location with: {b if b != 'not touched' else 'none'}")
        else:
            out.append(f"  {unit['id']}  {unit['kind']}  {unit['label']}")
            out.append(f"        A: {a};  B: {b}")
    return "\n".join(out)


def build_pair_prompt(issue: dict, patches: dict, units: list[dict],
                      order: tuple[str, str]) -> str:
    first, second = patches[order[0]], patches[order[1]]
    return "\n\n".join([
        render_issue(issue), render_locations_changed(first, second),
        render_patch(first, "A"), render_patch(second, "B"),
        render_units(units, order),
        "Return JSON with exactly this shape, one entry per unit, in the order listed:\n"
        + json.dumps(SCHEMA, indent=2)])


def build_repair_prompt(prompt: str, response: str, errors: list[str]) -> str:
    return (prompt + "\n\nYour previous answer was:\n" + response
            + "\n\nIt failed these automatic checks:\n- " + "\n- ".join(errors)
            + "\n\nReturn the complete corrected JSON object, with every unit scored for "
              "A and B. Cite only IDs that appear above.")
