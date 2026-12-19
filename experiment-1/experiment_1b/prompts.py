"""Experiment 1b: frozen prompt texts. Change PROMPT_VERSION whenever any text here changes."""
from __future__ import annotations

PROMPT_VERSION = "exp1b-v1"

SYSTEM = ("You check whether a code patch does what a software issue asks. "
          "Answer every question with exactly one word: Yes or No.")

EXPECTS_TEXT = {"change": "must change", "keep": "must stay the same"}


def _context(inp: dict) -> str:
    return (
        "ISSUE\n"
        f"{inp['problem_statement'].strip()}\n\n"
        "WHAT THE PATCH DOES\n"
        "(A description of the patch, written from its code and the code around it.)\n"
        f"{inp['candidate_intent'].strip()}\n"
    )


def _item_line(it: dict) -> str:
    return f"- {it['id']} ({EXPECTS_TEXT.get(it['expects'], it['expects'])}): {it['statement'].strip()}"


def _amb_line(it: dict) -> str:
    opts = "\n".join(f"    - {o.strip()}" for o in it.get("options", []))
    return f"- {it['id']}: {it['statement'].strip()}\n  Possible answers:\n{opts}"


def scored_items(inp: dict) -> list[dict]:
    """The items asked about one by one in score (b): FIX, RULE, STATE, PRES (not AMB)."""
    return [it for it in inp["checklist"] if it["scored_in_b"]]


def prompt_a(inp: dict) -> str:
    """Score (a), the main score: one overall question per instance."""
    reqs = "\n".join(_item_line(it) for it in scored_items(inp))
    ambs = [it for it in inp["checklist"] if not it["scored_in_b"]]
    open_points = ""
    if ambs:
        open_points = ("\n\nPOINTS THE ISSUE LEAVES OPEN\n"
                       "(The issue does not settle these.)\n"
                       + "\n".join(_amb_line(it) for it in ambs))
    return (
        _context(inp)
        + "\nREQUIREMENTS DERIVED FROM THE ISSUE\n"
        + reqs
        + open_points
        + "\n\nQUESTION\n"
        "Does this patch do what the issue asks, without changing behaviour that the issue "
        "or the existing code requires to stay the same?\n"
        "Answer with exactly one word, Yes or No."
    )


def prompt_b(inp: dict, it: dict) -> str:
    """Score (b), secondary: one question per checklist item."""
    return (
        _context(inp)
        + "\nREQUIREMENT\n"
        + _item_line(it)
        + "\n\nQUESTION\n"
        "Does this patch satisfy this requirement?\n"
        "Answer with exactly one word, Yes or No."
    )
