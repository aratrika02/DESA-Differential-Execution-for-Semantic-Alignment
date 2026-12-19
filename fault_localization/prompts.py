"""Prompt files (sections split by '=== NAME ===' lines) and the sha256 lock."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Dict, Optional

PROMPT_DIR = Path(__file__).parent / "prompts"


class PromptLockError(RuntimeError):
    pass


class PromptFile:
    def __init__(self, name: str, expected_sha256: Optional[str] = None):
        self.path = PROMPT_DIR / f"{name}.md"
        raw = self.path.read_text(encoding="utf-8")
        self.sha256 = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        if expected_sha256 and expected_sha256 != self.sha256:
            raise PromptLockError(f"{self.path.name} changed: sha256 {self.sha256} != locked {expected_sha256}")
        self.sections: Dict[str, str] = {}
        parts = re.split(r"^=== ([A-Z_]+) ===\n", raw, flags=re.M)
        for i in range(1, len(parts), 2):
            body = parts[i + 1]
            if body.endswith("\n"):
                body = body[:-1]
            self.sections[parts[i]] = body

    def get(self, section: str, **values) -> str:
        # one pass, so inserted values (code, issue text) are never substituted again
        return re.sub(r"\{(\w+)\}",
                      lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0),
                      self.sections[section])
