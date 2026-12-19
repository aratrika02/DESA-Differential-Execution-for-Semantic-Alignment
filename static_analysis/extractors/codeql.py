"""Stage 6 -- the CodeQL extractor.

LibCST answers "what did each patch change".  This answers "what does the
changed code have to do with the rest of the program", which is the question
the disjoint-symbols signal keeps running into.

On django-14434 the static layer already reports that gold and candidate touch
no symbol in common.  What it cannot report is that those two symbols are
caller and callee of each other -- and "the two patches went to different
places" and "one fixed the caller, the other fixed the callee" are different
findings.  Only the second matches what the hand-written obligation checker
concluded.

SEVEN FACT KINDS, ONE QUERY EACH
--------------------------------
    calls                       resolved call edges touching a changed symbol
    reads / writes              state a changed symbol loads or stores
    controls                    which calls a changed symbol's guards gate
    may_flow_to                 where a changed symbol's parameters end up
    depends_on                  what the changed module imports
    statically_reachable_from   who can reach the changed symbol, depth <= 3

Plus `selfcheck`, which is not a fact kind.  See `_selfcheck`.

THE NAMING BRIDGE
-----------------
CodeQL never builds a qualified name.  Every query reports (file, line) and
this module resolves that against the LibCST `defines` spans, so there is one
naming authority instead of two implementations of one convention that
disagree at `src/` layouts, namespace packages and re-exports.  A disagreement
between two such implementations would surface as a fact present in one arm
and absent in the other -- indistinguishable from real drift.

CodeQL's `Function` location is the `def` line only, verified on xarray:
`where` reports start 1743 and end 1743 for a function that runs to 1820.  So
the join tests whether the anchor line falls inside a LibCST span, and takes
the innermost span that contains it.  That is what puts a call inside a lambda
on `where.<lambda#1>` rather than on `where`.

WHAT HAPPENS WHEN IT CANNOT SEE
-------------------------------
Every failure mode here ends in a Gap, never in an exception and never in a
quiet absence:

    codeql not installed            absent gap on every kind
    database build failed           absent gap on every kind
    a query failed or timed out     absent gap on that kind
    selfcheck found no call graph   absent gap on every relational kind
    an endpoint matched no symbol   degraded gap on that file

The selfcheck one matters most.  `resolveCall` lives under `internal/` in the
CodeQL Python pack, so an upgrade can move it; the query would then return
zero rows, which looks exactly like a repository whose changed symbols call
nothing.  This layer has been caught by that shape twice already -- a profile
matching no files reported a clean run, an unverified `--repo` produced a
perfect fabricated signal -- so the extractor asks the database a question it
knows the answer to, and disbelieves a Python repository with no calls in it.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from ..keys import database_key, file_pack_hash, query_key
from ..schema import Fact, FactKind, Gap, Observation, Span, Symbol
from .base import Capability, ExtractorResult
from .naming import module_qname, strip_prefixes

NAME = "codeql"

PACK_DIR = Path(__file__).resolve().parent.parent / "codeql"
QUERY_DIR = PACK_DIR / "queries"


def _database_complete(path: Path) -> bool:
    """A database CodeQL finished building, not one a build was started in."""
    meta = path / "codeql-database.yml"
    if not meta.is_file() or not any(path.glob("db-*")):
        return False
    text = meta.read_text(encoding="utf-8", errors="replace")
    return "finalised: true" in text and "inProgress:" not in text

# Which query produces which fact kind.  `selfcheck` is deliberately absent:
# it produces no facts.
QUERY_KINDS: dict[str, FactKind] = {
    "calls": FactKind.CALLS,
    "passes": FactKind.PASSES,
    "reads": FactKind.READS,
    "writes": FactKind.WRITES,
    "controls": FactKind.CONTROLS,
    "mayflow": FactKind.MAY_FLOW_TO,
    "dependson": FactKind.DEPENDS_ON,
    "reachable": FactKind.STATICALLY_REACHABLE_FROM,
}

# Columns with a fixed meaning.  Everything else in a result row becomes a
# fact attribute, named after its column -- so a query can add an attribute by
# adding a column, and this file does not need to know about it.
ANCHOR_COLUMNS = frozenset({"sfile", "sline", "ofile", "oline", "oname"})

# Long enough for Django, short enough that a runaway query fails the run
# instead of hanging it.
DB_BUILD_TIMEOUT = 3600
QUERY_TIMEOUT = 1800


class CodeQLUnavailable(Exception):
    """Raised only inside this module; `run` turns it into Gaps."""


# --------------------------------------------------------------------------
# the naming bridge
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class _Entry:
    qname: str
    start: int
    end: int
    symbol_type: str = ""

    def width(self) -> int:
        return self.end - self.start


class SpanIndex:
    """Resolve a (file, line) anchor to the LibCST symbol that contains it.

    Innermost wins, so a call inside a lambda inside a method is attributed to
    the lambda.  Ties are broken by the narrower span, then by the longer
    qname, so the result never depends on iteration order -- the null test
    demands byte-identical output from two runs over the same source.
    """

    def __init__(self, entries: dict[str, list[_Entry]], modules: dict[str, str]):
        self._entries = entries
        self._modules = modules

    @classmethod
    def from_facts(cls, facts: Iterable[Fact], package_roots: Sequence[str] = ()) -> "SpanIndex":
        entries: dict[str, list[_Entry]] = {}
        prefixes = strip_prefixes(list(package_roots))
        for fact in facts:
            if fact.kind is not FactKind.DEFINES:
                continue
            span = fact.subject.span
            if span is None:
                continue
            entries.setdefault(span.file, []).append(
                _Entry(
                    fact.subject.qname,
                    span.start_line,
                    span.end_line,
                    fact.attrs.get("symbol_type", ""),
                )
            )
        modules = {}
        for path in entries:
            try:
                modules[path] = module_qname(path, prefixes)
            except ValueError:
                continue
        for values in entries.values():
            values.sort(key=lambda e: (e.width(), -len(e.qname), e.qname))
        return cls(entries, modules)

    def files(self) -> list[str]:
        return sorted(self._entries)

    def module_of(self, path: str) -> str | None:
        return self._modules.get(path)

    def resolve(self, path: str, line: int) -> str | None:
        """The innermost symbol whose span covers `line`, or None."""
        for entry in self._entries.get(path, ()):        # narrowest first
            if entry.start <= line <= entry.end:
                return entry.qname
        return None

    def resolve_or_module(self, path: str, line: int) -> str | None:
        """As `resolve`, falling back to the module for line-1 anchors.

        `depends_on` is a module-level fact and reports line 1, which is
        usually above every definition in the file.
        """
        return self.resolve(path, line) or self.module_of(path)


def looks_like_test(path: str) -> bool:
    """Is this file part of the repository's own test suite?

    Not every profile skips tests -- django and sphinx do, xarray, sympy and
    astropy do not -- so CodeQL finds inbound callers in test files for some
    repositories and not others.  Those callers are not evidence about the fix,
    they are evidence about the suite, and the two must not be mixed by
    accident: facts touching them carry `in_test_file=true` so a consumer can
    drop them wholesale, exactly as the gold firewall drops test coupling.

    They are tagged rather than discarded because the asymmetry is itself
    information. Gold patches never touch tests -- SWE-bench splits `patch`
    from `test_patch` -- so a candidate that does has widened its scope.
    """
    parts = Path(path).parts
    return (
        any(part in ("test", "tests", "testing") for part in parts)
        or Path(path).name.startswith("test_")
        or Path(path).stem.endswith("_test")
    )


# --------------------------------------------------------------------------
# the CLI
# --------------------------------------------------------------------------

def find_codeql(explicit: str | None = None) -> str | None:
    return explicit or shutil.which("codeql")


def codeql_version(binary: str) -> str:
    try:
        out = subprocess.run([binary, "version", "--format=json"],
                             capture_output=True, text=True, timeout=120)
        return json.loads(out.stdout)["version"]
    except Exception:                                     # noqa: BLE001
        return "unknown"


def _run(command: list[str], timeout: int, log: Path | None = None,
         stdout_only: bool = False) -> tuple[int, str]:
    """Run a codeql command.

    `stdout_only` exists because the JVM writes a `Picked up JAVA_TOOL_OPTIONS`
    banner to stderr on every invocation in some environments, and merging the
    streams puts that line in front of the JSON that `bqrs decode` writes to
    stdout. The parse then fails, every query returns no rows, and the run
    reports a repository with no relations in it -- a silent wrong answer of
    exactly the kind this layer is built to refuse. Diagnostics are still
    captured in the log.
    """
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s: {' '.join(command)}"
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text((done.stdout or "") + (done.stderr or ""), encoding="utf-8")
    if stdout_only:
        return done.returncode, done.stdout or ""
    return done.returncode, (done.stdout or "") + (done.stderr or "")


# --------------------------------------------------------------------------
# the extractor
# --------------------------------------------------------------------------

class CodeQLExtractor:
    """Relational facts.  Never raises; every blindness becomes a Gap.

    Unlike the LibCST extractor this one needs to be told what the patch
    changed, because its queries are seeded.  Seeds and the span index come
    from the LibCST pass and are supplied at construction, which keeps the
    `Extractor` protocol -- `capabilities(profile)` and `run(root, profile)` --
    unchanged.
    """

    name = NAME

    def __init__(
        self,
        span_index: SpanIndex,
        seed_qnames: Sequence[str],
        seed_spans: Sequence[tuple[str, int, int]] | None = None,
        cache_dir: Path | str = "cache",
        binary: str | None = None,
        kinds: Sequence[str] | None = None,
        tree_hash: str | None = None,
    ):
        self.span_index = span_index
        self.seed_qnames = sorted(set(seed_qnames))
        # Exact spans distinguish a property getter from its setter and allow
        # each patch arm to use only its own edit sites.  qnames remain as a
        # backwards-compatible fallback for callers that do not yet have the
        # richer Stage 0 manifest.
        self.seed_spans = (
            sorted(set((str(path), int(lo), int(hi))
                       for path, lo, hi in seed_spans))
            if seed_spans is not None else None
        )
        self.cache_dir = Path(cache_dir) / "codeql"
        # Normally read from the arm's manifest. The null test overrides it so
        # two copies of one tree get two databases instead of sharing one --
        # sharing would make the test pass without proving anything.
        self.tree_hash = tree_hash
        self.binary = find_codeql(binary)
        self.queries = list(kinds) if kinds else list(QUERY_KINDS)
        self.pack_hash = file_pack_hash(
            [PACK_DIR / "Sdsl.qll", *sorted(QUERY_DIR.glob("*.ql"))]
        )
        self.cli_version = codeql_version(self.binary) if self.binary else "absent"
        self.version = f"{self.cli_version}+pack{self.pack_hash}"
        self._observation = Observation(tool=NAME, tool_version=self.version)

    # ---- declared up front, before running -------------------------------

    def capabilities(self, profile) -> dict[FactKind, Capability]:
        """What can this tool see in THIS repository?

        `none` when the CLI is missing, so a run without CodeQL installed
        reports honestly rather than looking like a repository with no
        relations in it.  `partial` everywhere else, always: Python's dynamic
        dispatch, decorators, registration and monkey-patching mean a static
        call graph under-approximates by construction, and claiming `full`
        would be a claim this tool cannot support in any repository.
        """
        if not self.binary:
            return {kind: "none" for kind in QUERY_KINDS.values()}
        return {kind: "partial" for kind in QUERY_KINDS.values()}

    # ---- the run ---------------------------------------------------------

    def run(self, root, profile, only_files: Iterable[str] | None = None) -> ExtractorResult:
        started = time.time()
        result = ExtractorResult()
        root = Path(root).resolve()

        if not self.binary:
            result.gaps.append(self._blanket_gap(
                "the codeql CLI is not on PATH; no relational evidence was collected. "
                "Install it and re-run: every calls, reads, writes, controls, "
                "may_flow_to, depends_on and statically_reachable_from fact is "
                "missing, not absent."
            ))
            result.seconds = time.time() - started
            return result

        if not self.seed_qnames and not self.seed_spans:
            result.gaps.append(self._blanket_gap(
                "no seed symbols were supplied, so the queries had nothing to "
                "anchor on. This is a pipeline error, not a property of the code."
            ))
            result.seconds = time.time() - started
            return result

        database = self._database(root, profile, result)
        if database is None:
            result.seconds = time.time() - started
            return result

        work = self.cache_dir / "work" / database.name
        work.mkdir(parents=True, exist_ok=True)
        seeds_csv, files_csv, seed_spans = self._write_inputs(work)

        if not seed_spans:
            result.gaps.append(self._blanket_gap(
                f"none of the {len(self.seed_qnames)} changed symbols has a span in "
                "this arm, so the queries were not run. A symbol the patch deleted "
                "is expected here; all of them missing is a bridge failure."
            ))
            result.seconds = time.time() - started
            return result

        if not self._selfcheck(database, seeds_csv, files_csv, work, result):
            result.seconds = time.time() - started
            return result

        unresolved: dict[str, int] = {}
        for query in self.queries:
            self._one_query(query, database, seeds_csv, files_csv, work, result, unresolved)

        # One gap per file, not one per endpoint: a per-endpoint gap report on
        # Django would bury the real blind spots under thousands of rows.
        for path, count in sorted(unresolved.items()):
            result.gaps.append(Gap(
                tool=NAME,
                kinds=tuple(QUERY_KINDS.values()),
                scope=path,
                severity="degraded",
                reason=f"{count} CodeQL endpoint(s) in this file matched no LibCST "
                       "symbol; those relations were dropped rather than named",
            ))

        result.files_seen = len(self.span_index.files())
        result.seconds = time.time() - started
        return result

    # ---- database --------------------------------------------------------

    def _database(self, root: Path, profile, result: ExtractorResult) -> Path | None:
        """Build or reuse the database for this tree.

        Keyed by `database_key`, which deliberately excludes the query
        version: editing a .ql must never rebuild a Django database. That is
        the whole point of the two-level split in keys.py, and the first
        version of this method threw it away by passing `pack_hash` as the
        extractor version -- so adding one query would have rebuilt every
        database in the cache, twenty minutes of work to change nothing about
        what was extracted. The extractor is pinned by the CodeQL bundle, so
        the CLI version identifies it.

        The profile IS in the key even though extraction ignores it -- the
        whole tree is extracted and filtering happens at query time -- which
        costs a rebuild on a profile edit. That is the documented contract and
        it errs the safe way: a database can never outlive the settings it was
        gathered under.
        """
        key = database_key(
            self.tree_hash or _tree_hash(root, result),
            profile, self.cli_version, f"python-extractor@{self.cli_version}",
        )
        path = self.cache_dir / "db" / key
        if _database_complete(path):
            return path
        if path.exists():
            # codeql-database.yml is written when a build STARTS, so its
            # presence alone does not mean the build finished. An interrupted
            # build (Ctrl-C kills this process before the cleanup below runs)
            # leaves `finalised: false` and no db-python/, and reusing it made
            # every query fail -- django__django-11749 base, 2026-10-06.
            shutil.rmtree(path, ignore_errors=True)

        path.parent.mkdir(parents=True, exist_ok=True)
        code, output = _run(
            [self.binary, "database", "create", str(path),
             "--language=python", f"--source-root={root}", "--overwrite"],
            timeout=DB_BUILD_TIMEOUT,
            log=self.cache_dir / "logs" / f"{key}.log",
        )
        if code != 0 or not _database_complete(path):
            shutil.rmtree(path, ignore_errors=True)
            result.gaps.append(self._blanket_gap(
                f"codeql database create failed (exit {code}); "
                f"last output: {output.strip()[-300:]}"
            ))
            return None
        return path

    # ---- queries ---------------------------------------------------------

    def _write_inputs(self, work: Path) -> tuple[Path, Path, list[tuple[str, int, int]]]:
        """The two external predicates, as CSV.

        Seeds go in as DATA rather than generated QL so the pack compiles once
        instead of once per instance per arm -- about 40 seconds a query, eight
        queries, three arms, six instances.
        """
        spans: list[tuple[str, int, int]] = list(self.seed_spans or ())
        if self.seed_spans is None:
            for qname in self.seed_qnames:
                spans.extend(self._spans_of(qname))

        seeds_csv = work / "seeds.csv"
        seeds_csv.write_text(
            "".join(f'"{f}",{lo},{hi}\n' for f, lo, hi in sorted(set(spans))),
            encoding="utf-8",
        )
        files_csv = work / "files.csv"
        files_csv.write_text(
            "".join(f'"{f}"\n' for f in self.span_index.files()), encoding="utf-8"
        )
        return seeds_csv, files_csv, spans

    def _spans_of(self, qname: str) -> list[tuple[str, int, int]]:
        """Return every definition span for a qualified name.

        Python permits multiple definitions with the same qualified name,
        most notably a property getter and its ``@name.setter``.  Selecting
        one span made the chosen accessor depend on body length, so a patch
        that enlarged the setter could silently switch analysis to the
        unchanged getter in one arm.

        A class seed is narrowed to its header: its full LibCST span contains
        every method, which would turn all sibling methods into seeds.  The
        header ends immediately before the first nested definition, retaining
        decorated class anchors without admitting any member scope.
        """
        found: list[tuple[str, int, int]] = []
        for path, entries in self.span_index._entries.items():   # noqa: SLF001
            for entry in entries:
                if entry.qname == qname:
                    end = entry.end
                    if entry.symbol_type == "class":
                        child_starts = [
                            other.start for other in entries
                            if other.qname.startswith(entry.qname + ".")
                            and entry.start < other.start <= entry.end
                        ]
                        if child_starts:
                            end = min(child_starts) - 1
                    found.append((path, entry.start, end))
        return sorted(set(found))

    def _selfcheck(self, database: Path, seeds: Path, files: Path,
                   work: Path, result: ExtractorResult) -> bool:
        """Ask the database a question whose answer is known.

        A Python repository has calls in it.  Zero resolved calls means the
        call graph is unavailable -- most likely because `resolveCall` moved in
        a CodeQL upgrade -- and every relational fact from this run would be a
        silent absence.  Refuse to produce them.
        """
        rows = self._query_rows("selfcheck", database, seeds, files, work)
        if rows is None:
            result.gaps.append(self._blanket_gap(
                "the self-check query did not run, so the call graph could not be "
                "confirmed; no relational facts were collected"
            ))
            return False
        counts = rows[0] if rows else {}
        resolved = int(counts.get("resolved_calls", 0) or 0)
        if resolved == 0:
            result.gaps.append(self._blanket_gap(
                f"the database reports {counts.get('all_calls', 0)} call sites and "
                "0 resolved call targets. A Python repository does not have an "
                "empty call graph, so this is a broken call resolution "
                "(`resolveCall` may have moved in this CodeQL version), not an "
                "absence of relations."
            ))
            return False
        return True

    def _one_query(self, query: str, database: Path, seeds: Path, files: Path,
                   work: Path, result: ExtractorResult,
                   unresolved: dict[str, int]) -> None:
        kind = QUERY_KINDS[query]
        rows = self._query_rows(query, database, seeds, files, work)
        if rows is None:
            result.gaps.append(Gap(
                tool=NAME,
                kinds=(kind,),
                scope=".",
                severity="absent",
                reason=f"the {query} query failed or timed out; {kind.value} evidence "
                       "is missing for this arm, not absent from the code",
            ))
            return
        for row in rows:
            fact = self._to_fact(kind, query, row, unresolved)
            if fact is not None:
                result.facts.append(fact)

    def _query_rows(self, query: str, database: Path, seeds: Path, files: Path,
                    work: Path) -> list[dict] | None:
        """Run one query, with the result cached by `query_key`."""
        key = self._query_cache_key(query, database, seeds, files)
        cached = self.cache_dir / "results" / f"{key}-{query}.json"
        if cached.exists():
            try:
                return json.loads(cached.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                cached.unlink(missing_ok=True)

        bqrs = work / f"{query}.bqrs"
        code, _ = _run(
            [self.binary, "query", "run",
             f"--database={database}",
             f"--external=seedSpan={seeds}",
             f"--external=analysedFile={files}",
             f"--output={bqrs}",
             str(QUERY_DIR / f"{query}.ql")],
            timeout=QUERY_TIMEOUT,
            log=self.cache_dir / "logs" / f"{database.name}-{query}.log",
        )
        if code != 0 or not bqrs.exists():
            return None

        code, output = _run(
            [self.binary, "bqrs", "decode", "--format=json", str(bqrs)],
            timeout=600,
            stdout_only=True,
        )
        if code != 0:
            return None
        rows = _decode(output)
        if rows is None:
            return None

        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps(rows, indent=2, sort_keys=True), encoding="utf-8")
        return rows

    def _query_cache_key(self, query: str, database: Path, seeds: Path,
                         files: Path) -> str:
        # Cache the inputs CodeQL actually receives, not only their qnames.
        # One qname can expand to several spans (for example a property getter
        # and setter), and changing that expansion must invalidate results even
        # when the database, query pack, and qname list are unchanged.
        return query_key(database.name, self.pack_hash, [
            f"query={query}",
            f"seeds={seeds.read_text(encoding='utf-8')}",
            f"files={files.read_text(encoding='utf-8')}",
        ])

    # ---- rows to facts ---------------------------------------------------

    def _to_fact(self, kind: FactKind, query: str, row: dict,
                 unresolved: dict[str, int]) -> Fact | None:
        subject_file = row.get("sfile")
        subject_line = row.get("sline")
        if not subject_file or subject_line is None:
            return None

        if kind is FactKind.DEPENDS_ON:
            subject = self.span_index.resolve_or_module(subject_file, int(subject_line))
        else:
            subject = self.span_index.resolve(subject_file, int(subject_line))
        if subject is None:
            unresolved[subject_file] = unresolved.get(subject_file, 0) + 1
            return None

        object_name: str | None = None
        object_file = row.get("ofile")
        if object_file:
            object_name = self.span_index.resolve(object_file, int(row.get("oline") or 0))
            if object_name is None:
                unresolved[object_file] = unresolved.get(object_file, 0) + 1
                return None
        elif row.get("oname"):
            object_name = str(row["oname"])

        attrs = {
            column: str(value)
            for column, value in sorted(row.items())
            if column not in ANCHOR_COLUMNS and value not in (None, "")
        }
        # Tagged, not dropped -- see `looks_like_test`.
        if looks_like_test(subject_file) or (object_file and looks_like_test(object_file)):
            attrs["in_test_file"] = "true"

        # The span is evidence, never identity: a patch that inserts three
        # lines moves every anchor below it, and identity that moved with them
        # would make the whole file look changed.
        span = Span(file=subject_file, start_line=int(subject_line), end_line=int(subject_line))

        return Fact(
            kind=kind,
            subject=Symbol(qname=subject, span=span),
            object=Symbol(qname=object_name) if object_name else None,
            relation=kind.value,
            attrs=attrs,
            # `possible`, never `definite`. A resolved call target is CodeQL's
            # best model of a dynamic language, not a fact about execution --
            # the same reason the kind is `statically_reachable_from` and not
            # `reachable_from`.
            confidence="possible",
            observations=(Observation(tool=NAME, tool_version=self.version, query=query),),
        )

    # ---- helpers ---------------------------------------------------------

    def _blanket_gap(self, reason: str) -> Gap:
        return Gap(
            tool=NAME,
            kinds=tuple(QUERY_KINDS.values()),
            scope=".",
            severity="absent",
            reason=reason,
        )


def _decode(output: str) -> list[dict] | None:
    """`bqrs decode --format=json` -> a list of {column: value}."""
    try:
        payload = json.loads(output)
    except json.JSONDecodeError:
        return None
    for table in payload.values():
        columns = [c.get("name") or f"col{i}" for i, c in enumerate(table.get("columns", []))]
        return [dict(zip(columns, row)) for row in table.get("tuples", [])]
    return []


def _tree_hash(root: Path, result: ExtractorResult) -> str:
    """The arm's source hash, read from the manifest the input layer wrote.

    Falls back to the path only if the manifest is unreadable, and says so --
    a database keyed by a path rather than by content is exactly the silent
    mismatch this layer exists to prevent.
    """
    manifest = root.parent / "input_manifest.json"
    if manifest.exists():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            for arm in data.get("arms", {}).values():
                if Path(arm["path"]).name == root.name:
                    return arm["source_hash"]
        except Exception:                                  # noqa: BLE001
            pass
    result.gaps.append(Gap(
        tool=NAME,
        kinds=tuple(QUERY_KINDS.values()),
        scope=".",
        severity="degraded",
        reason=f"no source hash for {root.name}; the CodeQL database is keyed by "
               "path instead of content, so a rebuilt arm may reuse a stale database",
    ))
    return f"path:{root}"
