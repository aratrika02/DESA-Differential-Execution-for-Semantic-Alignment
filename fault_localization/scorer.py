"""Relevance-scoring sub-agent (OrcaLoca section 3.3, Orcar/code_scorer.py).

One LLM call per code piece: "how likely will this code need to be modified to solve the issue",
an integer 0-100. Calls run in parallel, in groups of `batch` (OrcaLoca: 10).
Cheaper models sometimes add words around the number; the first integer 0-100 in the answer is
taken. An answer without one, or a failed call, scores 0 and is recorded as unparsed/failed.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional

from .llm import LLMError, OpenRouterClient, RoleConfig
from .prompts import PromptFile

_INT = re.compile(r"(?<!\d)(\d{1,3})(?!\d)")


def parse_score(text: str) -> Optional[int]:
    t = text.strip()
    if re.fullmatch(r"\d{1,3}", t) and int(t) <= 100:
        return int(t)
    for m in _INT.finditer(t):
        v = int(m.group(1))
        if 0 <= v <= 100:
            return v
    return None


class CodeScorer:
    def __init__(self, client: OpenRouterClient, rc: RoleConfig, prompt: PromptFile,
                 problem_statement: str, batch: int = 10):
        self.client = client
        self.rc = rc
        self.prompt = prompt
        self.problem = problem_statement
        self.batch = batch

    def _messages(self, code: str) -> List[dict]:
        return [
            {"role": "system", "content": self.prompt.get("SYSTEM")},
            {"role": "user", "content": self.prompt.get("PROBLEM", problem_statement=self.problem)},
            {"role": "user", "content": code},
            {"role": "user", "content": self.prompt.get("ORDER")},
        ]

    def _one(self, code: str) -> dict:
        try:
            r = self.client.chat(self._messages(code), self.rc, role="scorer",
                                 prompt_hash=self.prompt.sha256, json_mode=False)
        except LLMError as e:
            return {"score": 0, "status": "failed", "raw": str(e)[:300]}
        s = parse_score(r.text)
        if s is None:
            return {"score": 0, "status": "unparsed", "raw": r.text[:300]}
        return {"score": s, "status": "ok", "raw": r.text[:50]}

    def score(self, codes: List[str]) -> List[dict]:
        out: List[dict] = []
        with ThreadPoolExecutor(max_workers=self.batch) as pool:
            for i in range(0, len(codes), self.batch):
                out.extend(pool.map(self._one, codes[i:i + self.batch]))
        return out
