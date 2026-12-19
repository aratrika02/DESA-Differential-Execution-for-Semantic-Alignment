"""Mine code-like tokens from a problem statement.  Pure text processing.

Problem statements mix prose, the reporter's own example code and excerpts of
library code (tracebacks).  Mining is deliberately generous; whether a token
names something in the repository is decided later, against the base symbol
index.  Each token keeps HOW it appeared (`kinds`), because a backticked or
traceback name is much stronger evidence than a word in an example script.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .schema import Identifier

URL = re.compile(r"(?:https?://|www\.)\S+|\S+@\S+\.\w+")
FENCE = re.compile(r"```[^\n]*\n(.*?)(?:```|\Z)", re.S)
BACKTICK = re.compile(r"(?<!`)`([^`\n]{1,160})`(?!`)")
TB_FRAME = re.compile(r'File "([^"\n]+)", line (\d+), in ([A-Za-z_<>][\w<>]*)')
TB_NUMBERED = re.compile(r"^\s*(?:-+>\s*)?\d{1,6}\s+(\S.*\S)\s*$")
DOTTED = re.compile(r"(?<![\w.])([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)")
PATH = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)*[\w-]+\.pyi?)\b")
OPTION = re.compile(r"(?<![\w:-]):([a-z][a-z0-9_-]*[a-z0-9]):(?![\w:-])"
                    r"|(?<![\w-])--([a-z][a-z0-9-]*[a-z0-9])\b")
EXCEPTION = re.compile(r"\b([A-Z][A-Za-z0-9]*(?:Error|Exception|Warning))\b")
CALL = re.compile(r"(?<![\w])([A-Za-z_]\w*)\s*\(")
KWARG = re.compile(r"[(,]\s*([a-z_]\w*)\s*=(?!=)")
SNAKE = re.compile(r"(?<![\w.])(_*[A-Za-z][A-Za-z0-9]*(?:_+[A-Za-z0-9]+)+_*|_{1,2}[a-z]\w*)(?![\w])")
# Two or more capitals and at least one lower-case letter: QuerySet, DataArray,
# and acronym-led names such as URLValidator or HTTPResponse.
CAMEL = re.compile(r"(?<![\w.])((?=[A-Za-z0-9]*[A-Z][A-Za-z0-9]*[A-Z])(?=[A-Za-z0-9]*[a-z])[A-Z][A-Za-z0-9]+)(?![\w])")
CAPITALIZED = re.compile(r"(?<=[a-z,;]\s)([A-Z][a-z]{2,})(?![\w.])")
IMPORT_AS = re.compile(r"^[ \t]*import[ \t]+([\w.]+)[ \t]+as[ \t]+(\w+)", re.M)
FROM_IMPORT = re.compile(r"^[ \t]*from[ \t]+([\w.]+)[ \t]+import[ \t]+\(?([\w \t,]+)\)?[ \t]*$", re.M)

STRONG_KINDS = {"backtick", "traceback_frame", "traceback_source", "dotted", "path",
                "option", "exception", "snake_case", "camel_case"}
PYTHON_NOISE = {
    "print", "len", "str", "int", "list", "dict", "set", "tuple", "type", "range",
    "isinstance", "super", "self", "cls", "def", "class", "return", "lambda",
    "import", "from", "if", "for", "while", "with", "assert", "open", "object",
    "True", "False", "None", "pickle", "loads", "dumps",
}


@dataclass
class Mined:
    identifiers: list[Identifier]
    aliases: dict[str, str]
    source_lines: list[str]
    code_regions: list[tuple[int, int]] = field(default_factory=list)
    # (path, line, function, source line under the frame -- "" if none)
    frames: list[tuple[str, int, str, str]] = field(default_factory=list)


def mine(text: str) -> Mined:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    clean = URL.sub(lambda m: " " * len(m.group(0)), text)   # keep offsets stable
    regions = _code_regions(clean)
    found: dict[str, dict] = {}

    def add(token: str, kind: str, offset: int) -> None:
        token = token.strip().strip(".,;:()[]{}'\"")
        if not token or len(token) > 120 or token in PYTHON_NOISE:
            return
        name = token.rsplit(".", 1)[-1].rsplit("/", 1)[-1]
        if kind == "path":
            name = token
        if not re.match(r"^[A-Za-z_][\w./-]*$", token):
            return
        entry = found.setdefault(token, {"kinds": set(), "offset": offset, "name": name})
        entry["kinds"].add(kind)
        entry["offset"] = min(entry["offset"], offset)

    in_code = lambda pos: any(a <= pos < b for a, b in regions)

    # backticks: strongest prose signal; also mine their insides
    for m in BACKTICK.finditer(clean):
        inner = m.group(1).strip()
        opt = OPTION.fullmatch(inner)
        if opt:
            add(opt.group(1) or opt.group(2), "option", m.start(1))
            continue
        for d in DOTTED.finditer(inner):
            add(d.group(1), "backtick", m.start(1) + d.start(1))
        bare = re.fullmatch(r"[A-Za-z_]\w*(?:\(\))?", inner)
        if bare:
            add(inner.rstrip("()"), "backtick", m.start(1))

    for m in TB_FRAME.finditer(clean):
        add(m.group(1), "path", m.start(1))
        add(m.group(3), "traceback_frame", m.start(3))

    for m in OPTION.finditer(clean):
        add(m.group(1) or m.group(2), "option", m.start())
    for m in EXCEPTION.finditer(clean):
        add(m.group(1), "exception", m.start(1))
    for m in PATH.finditer(clean):
        add(m.group(1), "path", m.start(1))
    for m in DOTTED.finditer(clean):
        token = m.group(1)
        parts = token.split(".")
        if parts[-1] in {"py", "pyi", "txt", "rst", "html", "com", "org"}:
            continue
        if sum(len(p) == 1 for p in parts) * 2 >= len(parts):   # e.g., i.e
            continue
        add(token, "dotted", m.start(1))

    # `values()` written in prose is code even outside a code block.
    for m in re.finditer(r"(?<![\w.])([A-Za-z_]\w*)\(\)", clean):
        if not in_code(m.start(1)):
            add(m.group(1), "call", m.start(1))
    for m in SNAKE.finditer(clean):
        if not in_code(m.start(1)):
            add(m.group(1), "snake_case", m.start(1))
    for m in CAMEL.finditer(clean):
        if not in_code(m.start(1)):
            add(m.group(1), "camel_case", m.start(1))
    # A capitalised word in mid-sentence ("passed as an argument to Columns")
    # may be a class name.  Weak: resolved only against class definitions.
    for m in CAPITALIZED.finditer(clean):
        if not in_code(m.start(1)):
            add(m.group(1), "capitalized", m.start(1))

    source_lines: list[str] = []
    for start, end in regions:
        block = clean[start:end]
        for m in CALL.finditer(block):
            before = block[max(0, m.start() - 6):m.start()]
            if re.search(r"\b(def|class)\s+$", before):
                continue
            add(m.group(1), "call", start + m.start(1))
        for m in KWARG.finditer(block):
            add(m.group(1), "keyword_argument", start + m.start(1))
        for line in block.split("\n"):
            numbered = TB_NUMBERED.match(line)
            candidate = numbered.group(1) if numbered else line.strip()
            if numbered:
                for d in DOTTED.finditer(candidate):
                    add(d.group(1), "traceback_source", start)
                for c in CALL.finditer(candidate):
                    add(c.group(1), "traceback_source", start)
            if _code_like(candidate) and candidate not in source_lines:
                source_lines.append(candidate)
    # The line under a traceback frame is library source.
    frames: list[tuple[str, int, str, str]] = []
    for m in TB_FRAME.finditer(clean):
        following = clean[m.end():].split("\n", 2)
        under = following[1].strip() if len(following) > 1 else ""
        if under.startswith(("File ", "Traceback")) or TB_FRAME.search(under):
            under = ""
        frames.append((m.group(1), int(m.group(2)), m.group(3), under))
        if _code_like(under) and under not in source_lines:
            source_lines.append(under)

    aliases = {alias: module for module, alias in IMPORT_AS.findall(clean)}
    for module, names in FROM_IMPORT.findall(clean):
        for name in re.split(r"[\s,]+", names.strip()):
            if name and name != "as":
                aliases.setdefault(name, f"{module}.{name}")

    declarations = example_declaration_spans(clean)
    identifiers = []
    for token, entry in sorted(found.items(), key=lambda item: (item[1]["offset"], item[0])):
        kinds = sorted(entry["kinds"])
        identifiers.append(Identifier(
            text=token, name=entry["name"], kinds=kinds, offset=entry["offset"],
            strength="strong" if STRONG_KINDS & set(kinds) else "weak",
            example_definition_only=_only_in(entry["name"], kinds, clean, declarations),
        ))
    return Mined(identifiers, aliases, source_lines, regions, frames)


def _code_regions(text: str) -> list[tuple[int, int]]:
    """Fenced blocks, Trac-style indented blocks, and backtick spans."""
    regions = [(m.start(1), m.end(1)) for m in FENCE.finditer(text)]
    offset = 0
    for line in text.split("\n"):
        end = offset + len(line)
        if (line.startswith("\t") or line.startswith("    ")) and line.strip():
            regions.append((offset, end))
        elif _looks_like_code_line(line):
            regions.append((offset, end))
        offset = end + 1
    regions.extend((m.start(1), m.end(1)) for m in BACKTICK.finditer(text))
    return sorted(regions)


def _looks_like_code_line(line: str) -> bool:
    stripped = line.strip()
    return bool(re.match(
        r"^(import |from \w|def |class |return |raise |@\w|\w[\w.]*\s*=\s*\S|"
        r"\w[\w.]*\(.*\)\s*$|>>> |\.\.\. )", stripped))


def _code_like(line: str) -> bool:
    return (len(line) >= 18 and any(c in line for c in "(=.[")
            and not line.startswith(("#", ">>>", "...", "File ", "Traceback"))
            and " " in line)


CLASS_HEADER = re.compile(r"^([ \t]*)class[ \t]+\w+[ \t]*(?:\([^)]*\))?[ \t]*:[ \t]*$")
FIELD_LINE = re.compile(r"^[ \t]*\w+[ \t]*(?::[^=\n]+)?=(?!=)")


def example_declaration_spans(text: str) -> list[tuple[int, int]]:
    """Character spans of class-level assignments in classes the reporter
    wrote, e.g. the field declarations of an example Django model:

        class Toy(models.Model):
            name = models.CharField(max_length=16)    <- span

    Method bodies and the class header are not included: a reporter's code
    that calls an API, or subclasses one, may well be exercising the bug.
    """
    spans: list[tuple[int, int]] = []
    lines = text.split("\n")
    starts, offset = [], 0
    for line in lines:
        starts.append(offset)
        offset += len(line) + 1
    i = 0
    while i < len(lines):
        header = CLASS_HEADER.match(lines[i])
        if not header:
            i += 1
            continue
        outer = _indent(header.group(1))
        body_indent = None
        j = i + 1
        while j < len(lines):
            line = lines[j]
            if not line.strip():
                j += 1
                continue
            indent = _indent(line[: len(line) - len(line.lstrip())])
            if indent <= outer:
                break
            if body_indent is None:
                body_indent = indent
            if indent == body_indent and FIELD_LINE.match(line):
                spans.append((starts[j], starts[j] + len(line)))
            j += 1
        i = j
    return spans


def _indent(ws: str) -> int:
    return len(ws.expandtabs(8))


def _only_in(name: str, kinds: list[str], text: str, spans: list[tuple[int, int]]) -> bool:
    if not spans or "path" in kinds or set(kinds) & {"backtick", "traceback_frame",
                                                     "traceback_source", "option"}:
        return False
    hits = [m.start() for m in re.finditer(r"(?<![\w])" + re.escape(name) + r"(?![\w])", text)]
    return bool(hits) and all(any(a <= h < b for a, b in spans) for h in hits)
