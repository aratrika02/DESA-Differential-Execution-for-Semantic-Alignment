"""Deterministic retrieval of base-commit code relevant to an issue.

Signals (weights in brackets) -- every candidate records which fired and why:

  source_line_match [5]   a code line quoted in the issue (usually a traceback
                          excerpt) appears verbatim in a base file
  exact_qname [5]         a dotted name resolves to a qualified name
  traceback_frame [4]     a traceback frame names a function (in a named file);
                          resolved by file + name + the quoted source line when
                          the name alone is ambiguous
  name_match [1-3]        a backticked / snake_case / CamelCase / called name
  string_literal [3]      an option such as :private-members: appears as a
                          string literal in base code
  parameter_name [1]      a keyword argument from the issue is a parameter
  attribute_reference [1] a name is used as an attribute (`.name`, `name =`)
  lexical [<=2]           issue words match words in a definition's name
  path [0.5]              the issue names the file a candidate lives in
  in_title [1.5]          the name appears in the issue's title line
  variable_class_hint [1] a method of a class the issue refers to through a
                          variable named after it (`queryset.query` -> QuerySet)
  structural_* [1-1.5]    property accessor pairs, overrides (dunder overrides
                          only in context classes, at most 2 elsewhere),
                          containers, small-class members
  structural_reference [1.5]  a method (`self._values(...)`) or same-module
                          class (`ValuesIterable`) used in a strong candidate,
                          or a method it calls on another object whose name
                          only one definition has (`clone.query.set_empty()`)
  structural_parent [0.9] a parent class (depth <= 3) of a strong class candidate
  structural_inherited [1] a method a strong class runs without defining it,
                          when the issue's prose uses its name ("reduced" ->
                          `reduce`), following `super().name()` one step up

A name found only in the field declarations of a class the reporter wrote for
their example (`price = models.PositiveIntegerField()`) has its weight halved.

A name that matches many definitions has its weight scaled down (x 3/n), and
beyond `max_matches_per_identifier` it is recorded as ambiguous instead of
spraying candidates.  Retrieval never uses patches, tests or patch-seeded
evidence; it reads the base tree and base LibCST facts only.
"""

from __future__ import annotations

import re
from pathlib import Path

from input.profile import iter_files

from .identifiers import mine
from .issues import text_sha256
from .schema import (
    Candidate,
    Identifier,
    IssueRecord,
    Retrieval,
    RetrievalLimits,
    RetrievalReason,
    SourceExcerpt,
)
from .symbols import Symbol, SymbolIndex, fold, name_tokens

KIND_WEIGHT = {
    "traceback_frame": 4.0, "traceback_source": 4.0, "backtick": 3.0,
    "snake_case": 3.0, "camel_case": 3.0, "option": 3.0, "exception": 1.5,
    "dotted": 3.0, "capitalized": 1.5, "call": 1.0, "keyword_argument": 1.0,
}
STOPWORDS = set("""
about above after again against also always another anything because been before
being below between both cannot could does doing done down during each even every
example expected fails following from further have having here into itself just
like make many more most much must need never only other otherwise over same
should since some something still such than that their them then there these they
this those through under until used uses using very want were what when where
which while will with within without would your error issue problem result
results return returns value values case cases code work works working instead
currently behavior behaviour describe description solution alternative alternatives
considered prior discussion related request feature happened version environment
anything response verifiable complete minimal relevant output know need
""".split())


class _Texts:
    """Base file contents, read once each."""

    def __init__(self, root: Path, files: list[str]):
        self.root = Path(root)
        self.files = files
        self._cache: dict[str, list[str]] = {}
        self._raw: dict[str, str] = {}

    def raw(self, file: str) -> str:
        if file not in self._raw:
            path = self.root / file
            self._raw[file] = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        return self._raw[file]

    def lines(self, file: str) -> list[str]:
        if file not in self._cache:
            self._cache[file] = self.raw(file).splitlines()
        return self._cache[file]


class _Collector:
    def __init__(self, excluded_files: set[str] | None = None):
        self.reasons: dict[str, dict[tuple[str, str], RetrievalReason]] = {}
        self.excluded_files = excluded_files or set()
        self.excluded_hits: set[str] = set()

    def add(self, symbol: Symbol, signal: str, detail: str, weight: float) -> None:
        if weight <= 0:
            return
        if symbol.file in self.excluded_files:
            # Tests inside the package (e.g. xarray/tests) are not places a fix
            # is implemented; keep them out of the candidate list, count them.
            self.excluded_hits.add(symbol.stable_id)
            return
        slot = self.reasons.setdefault(symbol.stable_id, {})
        key = (signal, detail)
        if key not in slot or slot[key].weight < weight:
            slot[key] = RetrievalReason(signal=signal, detail=detail, weight=round(weight, 3))

    def score(self, stable_id: str) -> float:
        reasons = self.reasons.get(stable_id, {}).values()
        lexical = sum(r.weight for r in reasons if r.signal == "lexical")
        return round(sum(r.weight for r in reasons if r.signal != "lexical") + min(lexical, 2.0), 3)


def retrieve(issue: IssueRecord, *, index: SymbolIndex, base_root: Path, profile,
             limits: RetrievalLimits | None = None, relations=None) -> Retrieval:
    """`relations`, if given, is an issue-seeded relation provider (CodeQL on
    the base tree): called with the strongest candidates, it returns
    (qname, relation, seed_qname, distance) tuples and a status string."""
    limits = limits or RetrievalLimits()
    mined = mine(issue.problem_statement)
    package_files = sorted({
        p.relative_to(base_root).as_posix()
        for p in iter_files(Path(base_root), [".py"], profile.skip_dirs, profile.package_roots)
    } | set(index.files))
    texts = _Texts(base_root, package_files)
    from scope_analysis.stage0 import classify_file
    test_files = {f for f in package_files if classify_file(f, profile)[0] == "test"}
    found = _Collector(excluded_files=test_files)
    packages = {root.strip("/").split("/")[-1] for root in profile.package_roots}
    hinted = variable_class_hints(mined.identifiers, index, mined.aliases)
    context_classes = {
        ident.name for ident in mined.identifiers
        if ident.strength == "strong" and ident.name[:1].isupper()
        and not ident.example_definition_only and index.classes_named(ident.name)
    } | set(hinted)
    title_span = _title_span(issue.problem_statement)
    issue_files = {f for ident in mined.identifiers if "path" in ident.kinds
                   for f in [index.file_for_suffix(ident.text)] if f}

    resolved_identifiers: list[Identifier] = []
    for ident in mined.identifiers:
        resolved_identifiers.append(_resolve(
            ident, index=index, texts=texts, found=found, aliases=mined.aliases,
            packages=packages, context_classes=context_classes,
            issue_files=issue_files, limits=limits, title_span=title_span, hinted=hinted,
        ))

    _source_lines(mined.source_lines, index, texts, found)
    frame_hits = _traceback_frames(mined.frames, index, texts, found)
    resolved_identifiers = [_with_frame_hits(i, frame_hits) for i in resolved_identifiers]
    _lexical(issue.problem_statement, mined.code_regions, index, found, limits)
    for file in issue_files:
        for symbol in index.by_file.get(file, ()):
            if symbol.stable_id in found.reasons:
                found.add(symbol, "path", f"the issue names {file}", 0.5)
    _structural(index, found, context_classes)
    _references(index, texts, found)
    _inherited(index, texts, found, _issue_words(issue.problem_statement, mined.code_regions))
    codeql_status = "not_run"
    if relations is not None:
        codeql_status = _add_relations(relations, index, found)

    def lexical_only(sid: str) -> bool:
        return all(r.signal == "lexical" for r in found.reasons[sid].values())

    ranked = sorted(found.reasons, key=lambda sid: (
        -found.score(sid), lexical_only(sid), index.by_id[sid].qname, sid))
    chosen = ranked[: limits.max_candidates]
    budget = limits.max_total_excerpt_chars
    candidates = []
    for sid in chosen:
        symbol = index.by_id[sid]
        excerpt = _excerpt(symbol, index, texts, limits)
        if excerpt is not None:
            if len(excerpt.text) > budget:
                excerpt = None
            else:
                budget -= len(excerpt.text)
        candidates.append(Candidate(
            stable_id=sid, qname=symbol.qname, kind=symbol.kind, role=symbol.role,
            file=symbol.file, start_line=symbol.first_line, end_line=symbol.end,
            public=symbol.public, score=found.score(sid),
            reasons=sorted(found.reasons[sid].values(), key=lambda r: (-r.weight, r.signal, r.detail)),
            source=excerpt,
        ))

    counts = {"resolved": 0, "ambiguous": 0, "unresolved": 0, "not_searched": 0}
    for ident in resolved_identifiers:
        counts[ident.resolution] += 1
    return Retrieval(
        instance_id=issue.instance_id, repo=issue.repo, base_commit=issue.base_commit,
        problem_statement_sha256=text_sha256(issue.problem_statement),
        identifiers=resolved_identifiers, aliases=dict(sorted(mined.aliases.items())),
        source_lines=mined.source_lines, candidates=candidates, limits=limits,
        stats={
            "identifiers": len(resolved_identifiers),
            "strong_identifiers": sum(i.strength == "strong" for i in resolved_identifiers),
            **{f"identifiers_{k}": v for k, v in counts.items()},
            "symbols_indexed": len(index.symbols),
            "files_searched": len(package_files),
            "candidates_considered": len(found.reasons),
            "test_symbols_excluded": len(found.excluded_hits),
            "candidates_kept": len(candidates),
            "excerpt_chars": limits.max_total_excerpt_chars - budget,
        },
        codeql_status=codeql_status,
    )


# --------------------------------------------------------------------------
# identifier resolution
# --------------------------------------------------------------------------

def _title_span(text: str) -> tuple[int, int]:
    """Offsets of the first non-empty line (SWE-bench puts the title there)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    offset = 0
    for line in text.split("\n"):
        if line.strip():
            return offset, offset + len(line)
        offset += len(line) + 1
    return 0, 0


def variable_class_hints(identifiers, index: SymbolIndex, aliases: dict) -> dict[str, str]:
    """`queryset.query` in the issue: the variable `queryset` is named after
    the class QuerySet.  Returns {class name: variable as written}.  Only an
    exact match (ignoring case and underscores) counts."""
    hints: dict[str, str] = {}
    for ident in identifiers:
        if "dotted" not in ident.kinds or ident.example_definition_only:
            continue
        parts = ident.text.split(".")
        variable = parts[-2]
        if variable in {"self", "cls"} or variable in aliases or variable in index.modules \
                or any(m.endswith("." + variable) for m in index.modules):
            continue
        for cls in index.classes_by_folded.get(fold(variable), ()):
            hints.setdefault(cls.name, variable)
    return dict(sorted(hints.items()))


def _resolve(ident: Identifier, *, index, texts, found, aliases, packages,
             context_classes, issue_files, limits, title_span=(0, 0),
             hinted=None) -> Identifier:
    hinted = hinted or {}
    kinds = set(ident.kinds)
    best = max((KIND_WEIGHT.get(k, 0.0) for k in kinds), default=0.0)
    matches: list[Symbol] = []
    signal = "name_match"
    literal_hits = 0

    if kinds == {"path"}:
        file = index.file_for_suffix(ident.text)
        return ident.model_copy(update={
            "resolution": "resolved" if file else "unresolved",
            "matches": [], "literal_hits": 0,
        })

    if "option" in kinds:
        hits = _literal_symbols(ident.text, index, texts)
        literal_hits = len(hits)
        for symbol in hits[: limits.max_matches_per_identifier]:
            found.add(symbol, "string_literal",
                      f"'{ident.text}' appears as a string literal here",
                      3.0 * min(1.0, 3 / max(len(hits), 1)))
        attr = ident.text.replace("-", "_")
        attr_hits = _attribute_symbols(attr, index, texts)
        for symbol in attr_hits[: limits.max_matches_per_identifier]:
            found.add(symbol, "attribute_reference", f"uses .{attr}",
                      1.0 * min(1.0, 3 / max(len(attr_hits), 1)))
        literal_hits += len(attr_hits)
        status = ("ambiguous" if len(hits) > limits.max_matches_per_identifier
                  else "resolved" if hits or attr_hits else "unresolved")
        return ident.model_copy(update={
            "resolution": status,
            "matches": sorted({s.stable_id for s in hits[: limits.max_matches_per_identifier]}),
            "literal_hits": literal_hits,
        })

    if "dotted" in kinds or ("." in ident.text and kinds & {"backtick", "traceback_source"}):
        matches, signal = _resolve_dotted(ident.text, index, aliases, packages)
        if signal == "exact_qname":
            best = 5.0

    if not matches and "." not in ident.text:
        name = ident.name
        if "capitalized" in kinds and kinds <= {"capitalized"}:
            matches = index.classes_named(name)
        elif "exception" in kinds:
            matches = index.classes_named(name)
        else:
            matches = index.named(name)
        if "traceback_frame" in kinds and issue_files:
            in_files = [m for m in matches if m.file in issue_files]
            matches = in_files or matches
        if len(matches) > 3 and context_classes:
            narrowed = [m for m in matches
                        if m.container_name in context_classes or m.name in context_classes]
            matches = narrowed or matches
        if "traceback_frame" in kinds:
            signal = "traceback_frame"

    if "keyword_argument" in kinds:
        with_param = [s for s in index.symbols if ident.name in s.params and not s.is_lambda]
        if len(with_param) <= limits.max_matches_per_identifier * 3:
            for symbol in with_param:
                found.add(symbol, "parameter_name", f"takes parameter {ident.name}",
                          1.0 * min(1.0, 3 / max(len(with_param), 1)))

    lookup = re.search(r"(?:^|[a-z0-9])__([a-z][a-z0-9]*)$", ident.name) \
        or re.fullmatch(r"__([a-z][a-z0-9]*)", ident.name)
    if lookup and not ident.name.endswith("__"):
        # `__in` / `field__in`-style lookups: the bare name is registered by a
        # class attribute holding that string (e.g. `lookup_name = "in"`).
        bare = lookup.group(1)
        registered = _symbols_at(
            re.compile(r"^\s+\w+\s*=\s*['\"]" + re.escape(bare) + r"['\"]\s*$", re.M),
            index, texts)
        registered = [s for s in registered if s.kind == "class"]
        for symbol in registered[: limits.max_matches_per_identifier]:
            found.add(symbol, "string_literal",
                      f"class attribute registers '{bare}' ({ident.text})",
                      3.0 * min(1.0, 3 / max(len(registered), 1)))
        if registered:
            return ident.model_copy(update={
                "resolution": "ambiguous" if len(registered) > limits.max_matches_per_identifier
                else "resolved",
                "matches": sorted(s.stable_id for s in registered[: limits.max_matches_per_identifier]),
                "literal_hits": len(registered),
            })

    if not matches and kinds & {"snake_case", "backtick", "traceback_source"} and "." not in ident.text:
        attr_hits = _attribute_symbols(ident.name, index, texts)
        literal_hits = len(attr_hits)
        for symbol in attr_hits[: limits.max_matches_per_identifier]:
            found.add(symbol, "attribute_reference", f"uses {ident.name}",
                      1.0 * min(1.0, 3 / max(len(attr_hits), 1)))
        if attr_hits:
            return ident.model_copy(update={
                "resolution": "ambiguous" if len(attr_hits) > limits.max_matches_per_identifier else "resolved",
                "matches": [], "literal_hits": literal_hits,
            })

    if not matches:
        return ident.model_copy(update={"resolution": "unresolved", "matches": [],
                                        "literal_hits": literal_hits})
    if len(matches) > limits.max_matches_per_identifier:
        return ident.model_copy(update={"resolution": "ambiguous", "matches": [],
                                        "literal_hits": literal_hits})
    share = min(1.0, 3 / len(matches))
    weight = best * share
    detail = f"{ident.text} ({', '.join(sorted(kinds))})"
    if ident.example_definition_only:
        weight *= 0.5
        detail += "; only in the example's field declarations, halved"
    in_title = title_span[0] <= ident.offset < title_span[1]
    for symbol in matches:
        targets = [symbol]
        if symbol.is_lambda:
            parent = _named_parent(symbol, index)
            if parent:
                found.add(parent, signal, f"{ident.text} (enclosing)", weight)
                targets.append(parent)
        found.add(symbol, signal, detail, weight)
        for target in targets:
            if in_title:
                found.add(target, "in_title", f"{ident.text} is in the issue title", 1.5 * share)
            owner = target.container_name
            if owner in hinted and not target.is_lambda:
                found.add(target, "variable_class_hint",
                          f"member of {owner}, which the issue writes as `{hinted[owner]}`",
                          1.0 * share)
    return ident.model_copy(update={
        "resolution": "resolved",
        "matches": sorted(s.stable_id for s in matches),
        "literal_hits": literal_hits,
    })


def _resolve_dotted(text: str, index: SymbolIndex, aliases: dict, packages: set[str]):
    parts = [p for p in text.split(".") if p]
    if parts and parts[0] in aliases:
        parts = aliases[parts[0]].split(".") + parts[1:]
    if parts and parts[0] in {"self", "cls"}:
        parts = parts[1:]
    if not parts:
        return [], "name_match"
    if ".".join(parts) in index.modules:
        return [], "module"           # `django.db`: a package, not a definition in it
    exact = index.by_qname.get(".".join(parts), [])
    if exact:
        return list(exact), "exact_qname"
    for k in range(len(parts), 1, -1):
        tail = index.tail_matches(parts[-k:])
        if tail:
            return tail, "exact_qname"
    if len(parts) >= 2 and parts[0] in packages:
        prefix = ".".join(parts[:-1]) + "."
        under = [s for s in index.named(parts[-1]) if s.qname.startswith(prefix)]
        if not under:
            under = [s for s in index.named(parts[-1])
                     if s.qname.startswith(parts[0] + ".") and s.container == s.module]
        if under:
            return under, "name_match"
    if len(parts) >= 2:
        # `queryset.query`: a variable named after a class qualifies the name.
        owners = [c for c in index.symbols if c.kind == "class"
                  and c.name.lower() == parts[-2].lower()]
        qualified = [s for s in index.named(parts[-1])
                     if any(s.container == c.qname for c in owners)]
        if qualified:
            return qualified, "name_match"
    return [], "name_match"


def _named_parent(symbol: Symbol, index: SymbolIndex) -> Symbol | None:
    parents = [s for s in index.by_qname.get(symbol.container, ()) if not s.is_lambda]
    return parents[0] if parents else None


# --------------------------------------------------------------------------
# text searches over the base tree
# --------------------------------------------------------------------------

def _literal_symbols(text: str, index: SymbolIndex, texts: _Texts) -> list[Symbol]:
    pattern = re.compile(r"""(['"])""" + re.escape(text) + r"\1")
    return _symbols_at(pattern, index, texts)


def _attribute_symbols(name: str, index: SymbolIndex, texts: _Texts) -> list[Symbol]:
    if len(name) < 4:
        return []
    pattern = re.compile(r"\." + re.escape(name) + r"\b|\b" + re.escape(name) + r"\s*=(?!=)")
    return _symbols_at(pattern, index, texts)


def _symbols_at(pattern: re.Pattern, index: SymbolIndex, texts: _Texts) -> list[Symbol]:
    seen: dict[str, Symbol] = {}
    for file in texts.files:
        raw = texts.raw(file)
        if not pattern.search(raw):
            continue
        for number, line in enumerate(texts.lines(file), 1):
            if pattern.search(line):
                symbol = index.innermost(file, number, named_only=True)
                if symbol is not None:
                    seen.setdefault(symbol.stable_id, symbol)
    return sorted(seen.values(), key=lambda s: (s.file, s.first_line))


def _traceback_frames(frames, index: SymbolIndex, texts: _Texts, found: _Collector) -> dict:
    """Resolve each traceback frame to ONE definition: the function named in
    the frame, in the frame's file, whose body contains the quoted source line.
    Name-only lookup gives up on common names (`get_prep_value` is defined by
    17 classes in one file); file + name + source line pins it.  Line numbers
    are not used: the reporter's version rarely matches the base.  A frame so
    resolved replaces the weaker name-only frame evidence for that definition."""
    hits: dict[str, set[str]] = {}
    for path, _line, function, source in frames:
        file = index.file_for_suffix(path)
        norm = path.replace("\\", "/")
        if not file or not (norm == file or norm.endswith("/" + file)):
            continue                          # a file outside the repository
        named = [s for s in index.by_file.get(file, ())
                 if s.name == function and not s.is_lambda]
        if len(named) > 1 and source:
            exact = []
            for number, text in enumerate(texts.lines(file), 1):
                if text.strip() == source:
                    owner = index.innermost(file, number, named_only=True)
                    if owner is not None and owner.name == function and owner not in exact:
                        exact.append(owner)
            named = exact
        if len(named) != 1:
            continue                          # still ambiguous: leave it to name matching
        symbol = named[0]
        slot = found.reasons.get(symbol.stable_id, {})
        for key in [k for k, r in slot.items() if r.signal == "traceback_frame"]:
            del slot[key]
        found.add(symbol, "traceback_frame",
                  f"{file}: frame in {function}" + (f": {source[:70]}" if source else ""),
                  KIND_WEIGHT["traceback_frame"])
        hits.setdefault(function, set()).add(symbol.stable_id)
    return hits


def _with_frame_hits(ident: Identifier, frame_hits: dict) -> Identifier:
    if "traceback_frame" not in ident.kinds or ident.resolution == "resolved":
        return ident
    matches = frame_hits.get(ident.name)
    if not matches:
        return ident
    return ident.model_copy(update={"resolution": "resolved", "matches": sorted(matches)})


def _source_lines(lines: list[str], index: SymbolIndex, texts: _Texts, found: _Collector) -> None:
    for quoted in lines:
        locations = []
        for file in texts.files:
            if quoted not in texts.raw(file):
                continue
            for number, line in enumerate(texts.lines(file), 1):
                if line.strip() == quoted:
                    locations.append((file, number))
        if not locations or len(locations) > 3:
            continue            # absent, or too generic to point anywhere
        weight = 5.0 / len(locations)
        for file, number in locations:
            symbol = index.innermost(file, number)
            if symbol is None:
                continue
            found.add(symbol, "source_line_match", f"{file}:{number}: {quoted[:80]}", weight)
            if symbol.is_lambda:
                parent = _named_parent(symbol, index)
                if parent:
                    found.add(parent, "source_line_match",
                              f"{file}:{number}: {quoted[:80]} (enclosing)", weight)


def _stem(word: str) -> str:
    for suffix in ("ings", "ing", "ied", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def _lexical(text: str, code_regions, index: SymbolIndex, found: _Collector,
             limits: RetrievalLimits) -> None:
    prose = list(text)
    for start, end in code_regions:
        prose[start:end] = " " * (end - start)
    words = {_stem(w.lower()) for w in re.findall(r"[A-Za-z]{4,}", "".join(prose))}
    words -= {_stem(w) for w in STOPWORDS}
    if not words:
        return
    for symbol in index.symbols:
        if symbol.is_lambda:
            continue
        overlap = sorted(words & {_stem(t) for t in name_tokens(symbol.name)})
        if len(overlap) >= limits.min_lexical_tokens:
            found.add(symbol, "lexical", "issue words: " + ", ".join(overlap),
                      min(2.0, 0.5 * len(overlap)))


CODEQL_WEIGHT = {"caller": 1.0, "callee": 0.8, "upstream": 0.6}
MAX_CODEQL_ADDITIONS = 15


def issue_seeds(index: SymbolIndex, found: _Collector, limit: int = 8) -> list[Symbol]:
    """Strongest resolved candidates (score >= 3), excluding exceptions."""
    ranked = sorted(found.reasons, key=lambda sid: (-found.score(sid), sid))
    seeds = []
    for sid in ranked:
        symbol = index.by_id[sid]
        if found.score(sid) < 3.0 or symbol.is_lambda:
            continue
        if re.search(r"(Error|Exception|Warning)$", symbol.name):
            continue
        seeds.append(symbol)
        if len(seeds) == limit:
            break
    return seeds


def _add_relations(provider, index: SymbolIndex, found: _Collector) -> str:
    seeds = issue_seeds(index, found)
    if not seeds:
        return "no_seeds"
    rows, status = provider(seeds)
    added = 0
    for qname, relation, seed_qname, distance in rows:
        if added >= MAX_CODEQL_ADDITIONS:
            break
        targets = [s for s in index.by_qname.get(qname, ()) if not s.is_lambda]
        if not targets or relation not in CODEQL_WEIGHT:
            continue
        weight = CODEQL_WEIGHT[relation] / max(1, distance or 1)
        for target in targets:
            new = target.stable_id not in found.reasons
            found.add(target, f"codeql_{relation}",
                      f"{relation} of {seed_qname.rsplit('.', 1)[-1]}"
                      + (f" (distance {distance})" if distance else ""), weight)
            added += int(new)
    return status


MAX_DUNDER_OVERRIDES_OUTSIDE_CONTEXT = 2


def _is_dunder(name: str) -> bool:
    return name.startswith("__") and name.endswith("__") and len(name) > 4


def _structural(index: SymbolIndex, found: _Collector, context_classes=frozenset()) -> None:
    seeds = sorted((sid for sid in found.reasons if found.score(sid) >= 3.0),
                   key=lambda sid: (-found.score(sid), sid))[:15]
    containers: dict[str, int] = {}
    dunder_outside = 0
    for sid in seeds:
        symbol = index.by_id[sid]
        if symbol.kind == "class" and not re.search(r"(Error|Exception|Warning)$", symbol.name):
            # A small class that is a strong candidate (not an exception: a
            # named exception is usually the symptom, not the place to change): its methods are where a
            # change would actually go, so make them choosable.
            members = [s for s in index.by_file.get(symbol.file, ())
                       if s.container == symbol.qname and s.kind == "function"]
            if len(members) <= 10:
                for member in members:
                    found.add(member, "structural_member", f"method of {symbol.name}", 1.0)
        for other in index.accessors(symbol):
            found.add(other, "structural_property_pair",
                      f"{other.role} of the same property as {symbol.role}", 1.5)
        if symbol.kind == "function" and symbol.container != symbol.module:
            containers[symbol.container] = containers.get(symbol.container, 0) + 1
            owner = symbol.container_name
            related = []
            for child in sorted(index.children.get(owner, ())):
                related += [s for s in index.named(symbol.name) if s.container_name == child]
            for cls in index.by_qname.get(symbol.container, ()):
                for base in cls.bases:
                    base_name = re.sub(r"\[.*$", "", base).rsplit(".", 1)[-1]
                    related += [s for s in index.named(symbol.name) if s.container_name == base_name]
            related = [r for r in related if r.stable_id != sid]
            if _is_dunder(symbol.name):
                # `__str__` is overridden by hundreds of classes; only a related
                # class the issue itself points at is informative.
                inside = [r for r in related if r.container_name in context_classes]
                outside = [r for r in related if r.container_name not in context_classes]
                room = max(0, MAX_DUNDER_OVERRIDES_OUTSIDE_CONTEXT - dunder_outside)
                related = inside[:6] + outside[:room]
                dunder_outside += min(room, len(outside))
            for other in related[:6]:
                found.add(other, "structural_override",
                          f"same method in a related class ({other.container_name})", 1.0)
    for container, count in containers.items():
        if count >= 2:
            for cls in index.by_qname.get(container, ()):
                found.add(cls, "structural_container", f"contains {count} candidate methods", 1.0)


SELF_CALL = re.compile(r"\b(?:self|cls)\.([A-Za-z_]\w*)\s*\(")
ATTR_CALL = re.compile(r"\.\s*([A-Za-z_]\w*)\s*\(")
CLASS_REF = re.compile(r"(?<![\w.'\"])([A-Z][A-Za-z0-9]+)\b")
MAX_REFERENCE_SEEDS = 10
MAX_REFERENCES_PER_SEED = 4
MAX_REFERENCE_ADDITIONS = 12
# Too common to pin a call `x.name(...)` to one definition, even when only one
# definition in the code base carries the name.
GENERIC_CALL_NAMES = {"get", "set", "run", "call", "save", "copy", "items", "keys", "values",
                      "update", "filter", "clear", "close", "open", "read", "write", "send",
                      "start", "stop", "reset", "apply", "check", "clean", "load", "dump",
                      "parse", "render", "format", "build", "setup", "handle", "process",
                      "execute", "append", "extend", "remove", "add", "pop", "join", "split",
                      "lower", "upper", "strip", "replace", "startswith", "endswith", "encode",
                      "decode", "exclude", "annotate", "order_by", "first", "last", "count"}


def _unique_method(name: str, index: SymbolIndex) -> Symbol | None:
    """The one function/method named `name` in the whole code base, if exactly
    one exists and the name is specific enough to identify it."""
    if len(name) < 4 or name.startswith("__") or name in GENERIC_CALL_NAMES:
        return None
    named = index.named(name)
    if len(named) != 1 or named[0].kind != "function":
        return None
    return named[0]


def _references(index: SymbolIndex, texts: _Texts, found: _Collector) -> None:
    """What the strongest candidates use directly: methods of their own class
    called through `self`/`cls`, methods called through any other object when
    exactly one definition in the code base has that name (`clone.query.
    set_empty()` -> Query.set_empty), and classes defined in the same module.
    A cheap, CodeQL-free stand-in for "callees of a strong candidate"."""
    seeds = [index.by_id[sid] for sid in sorted(
        (sid for sid in found.reasons if found.score(sid) >= 3.0),
        key=lambda sid: (-found.score(sid), sid))]
    seeds = [s for s in seeds if s.kind == "function" and not s.is_lambda][:MAX_REFERENCE_SEEDS]
    added = 0
    for seed in seeds:
        body = "\n".join(texts.lines(seed.file)[seed.start:seed.end])   # after the def line
        targets: list[Symbol] = []
        for m in SELF_CALL.finditer(body):
            targets += [s for s in index.by_qname.get(f"{seed.container}.{m.group(1)}", ())
                        if s.kind == "function" and s.stable_id != seed.stable_id]
        for m in ATTR_CALL.finditer(body):
            if re.search(r"\b(?:self|cls)\s*$", body[:m.start()]):
                continue                       # handled above, within the class
            target = _unique_method(m.group(1), index)
            if target is not None and target.stable_id != seed.stable_id:
                targets.append(target)
        for m in CLASS_REF.finditer(body):
            name = m.group(1)
            if re.search(r"(Error|Exception|Warning)$", name) or name == seed.container_name:
                continue
            targets += [s for s in index.by_qname.get(f"{seed.module}.{name}", ())
                        if s.kind == "class"]
        seen: set[str] = set()
        owner = ".".join(seed.qname.split(".")[-2:])
        for target in targets:
            if target.stable_id in seen or len(seen) >= MAX_REFERENCES_PER_SEED:
                continue
            if added >= MAX_REFERENCE_ADDITIONS and target.stable_id not in found.reasons:
                continue
            seen.add(target.stable_id)
            added += int(target.stable_id not in found.reasons)
            found.add(target, "structural_reference", f"used by {owner}", 1.5)


MAX_PARENT_SEEDS = 6
PARENT_WEIGHT = 0.9        # below a keyword match: a parent class's excerpt is only its header
MAX_PARENT_DEPTH = 3
MAX_INHERITED_PER_CLASS = 4
MAX_INHERITED_ADDITIONS = 12


def _parent(cls: Symbol, base: str, index: SymbolIndex) -> Symbol | None:
    candidates = index.classes_named(re.sub(r"\[.*$", "", base).rsplit(".", 1)[-1])
    if len(candidates) > 1:
        candidates = [c for c in candidates if c.module == cls.module]
    return candidates[0] if len(candidates) == 1 else None


def _issue_words(text: str, code_regions) -> set[str]:
    """Lower-case prose words of the issue (code blocks blanked), no stopwords."""
    prose = list(text)
    for start, end in code_regions:
        prose[start:end] = " " * (end - start)
    return {w.lower() for w in re.findall(r"[A-Za-z]{4,}", "".join(prose))} - STOPWORDS


def _mentioned(name: str, words: set[str]) -> bool:
    """`reduce` is mentioned by "reduced"; a shared start of 5+ letters (or the
    whole token when shorter) counts, so word forms match."""
    for token in name_tokens(name):
        stem = token[:5] if len(token) >= 5 else token
        if any(w.startswith(stem) for w in words):
            return True
    return False


def _inherited(index: SymbolIndex, texts: _Texts, found: _Collector,
               words: set[str] = frozenset()) -> None:
    """Parent classes of strong class candidates, and the methods those
    classes actually run but do not define themselves.

    `AlterUniqueTogether` defines no `reduce`; the `reduce` it runs is
    `ModelOptionOperation.reduce`, which calls `super().reduce()` ->
    `ModelOperation.reduce`.  The behaviour of a named class often lives in
    such inherited code, so: each ancestor (bounded depth, unambiguous names
    only) at 0.9; and per class, up to 4 inherited methods whose name the
    issue's prose uses ("reduced" -> `reduce`), most-overridden first,
    following `super().name(...)` one definition further up, at 1.0.  An
    inherited method the issue does not mention is not added: a deep class
    (a Django Field) inherits dozens of helpers."""
    seeds = [index.by_id[sid] for sid in sorted(
        (sid for sid in found.reasons if found.score(sid) >= 3.0),
        key=lambda sid: (-found.score(sid), sid))]
    seeds = [s for s in seeds if s.kind == "class"
             and not re.search(r"(Error|Exception|Warning)$", s.name)][:MAX_PARENT_SEEDS]
    added = 0
    for seed in seeds:
        # method-resolution order for single inheritance, plus other bases after
        mro, frontier, seen = [], [seed], {seed.qname}
        for depth in range(1, MAX_PARENT_DEPTH + 1):
            nxt = []
            for cls in frontier:
                for base in cls.bases:
                    parent = _parent(cls, base, index)
                    if parent is None or parent.qname in seen:
                        continue
                    seen.add(parent.qname)
                    mro.append(parent)
                    nxt.append(parent)
                    found.add(parent, "structural_parent",
                              f"parent class of {seed.name}" + (f" (depth {depth})" if depth > 1
                                                                else ""), PARENT_WEIGHT)
            frontier = nxt
        own = {s.name for s in index.by_file.get(seed.file, ()) if s.container == seed.qname}
        runs: dict[str, list[Symbol]] = {}            # method name -> definitions it reaches
        for cls in mro:
            for method in index.by_file.get(cls.file, ()):
                if method.container != cls.qname or method.kind != "function" \
                        or method.is_lambda or method.name in own or _is_dunder(method.name):
                    continue
                chain = runs.get(method.name)
                if chain is None:
                    runs[method.name] = [method]
                elif _calls_super(chain[-1], texts) and len(chain) < 2:
                    chain.append(method)                # reached through super().name()
        ranked = sorted(((name, chain) for name, chain in runs.items()
                         if _mentioned(name, words)),
                        key=lambda kv: (-len(index.named(kv[0])), kv[0]))
        for name, chain in ranked[:MAX_INHERITED_PER_CLASS]:
            for method in chain:
                if added >= MAX_INHERITED_ADDITIONS and method.stable_id not in found.reasons:
                    continue
                added += int(method.stable_id not in found.reasons)
                found.add(method, "structural_inherited",
                          f"{seed.name} runs this inherited {name}", 1.0)


def _calls_super(method: Symbol, texts: _Texts) -> bool:
    body = "\n".join(texts.lines(method.file)[method.start:method.end])
    return bool(re.search(r"\bsuper\s*\([^)]*\)\s*\.\s*" + re.escape(method.name) + r"\s*\(", body))


def _excerpt(symbol: Symbol, index: SymbolIndex, texts: _Texts,
             limits: RetrievalLimits) -> SourceExcerpt | None:
    lines = texts.lines(symbol.file)
    if not lines:
        return None
    start, end = symbol.first_line, symbol.end
    body = lines[start - 1:end]
    if symbol.kind == "class":
        members = [s for s in index.by_file.get(symbol.file, ())
                   if s.container == symbol.qname and not s.is_lambda]
        if members:
            cut = min(m.first_line for m in members) - start
            header = lines[start - 1:start - 1 + cut]
            names = ", ".join(sorted({m.name for m in members}))
            body = header + [f"    # members: {names}"]
    truncated = len(body) > limits.max_lines_per_excerpt
    if truncated:
        body = body[: limits.max_lines_per_excerpt] + [
            f"    # ... {end - start + 1 - limits.max_lines_per_excerpt} more lines"]
    return SourceExcerpt(file=symbol.file, start_line=start,
                         end_line=min(end, start + len(body) - 1),
                         text="\n".join(body), truncated=truncated)
