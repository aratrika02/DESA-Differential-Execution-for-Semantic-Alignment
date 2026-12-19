/**
 * Shared definitions for the SDSL drift queries.
 *
 * SEEDS ARE DATA, NOT CODE
 * ------------------------
 * `seedSpan` is an EXTERNAL predicate, supplied at query time with
 *
 *     --external=seedSpan=seeds.csv
 *
 * That matters for cost, not elegance.  Compiling one of these queries takes
 * about 40 seconds; evaluating it takes about 15.  If the seed set were
 * written into the QL, every instance and every arm would be a different
 * program and would pay the compile again -- eight queries times three arms
 * times six instances is over an hour of compilation for a set of facts that
 * takes minutes to evaluate.  As data, the pack compiles once and the
 * compilation cache holds for every run afterwards.
 *
 * It also keeps `query_pack_hash` in keys.py stable and meaningful: the pack
 * hash tracks the QUERIES, and the seed digest tracks the SEEDS, exactly as
 * `query_key(db_key, query_pack_hash, seeds)` already assumed.
 *
 * NAMING IS NOT DONE HERE
 * -----------------------
 * These queries never build a qualified name.  They report (file, line) and
 * the Python side resolves that to a qname through the LibCST `defines`
 * spans it already has.
 *
 * The reason is that CodeQL and LibCST would otherwise be two independent
 * implementations of one naming convention, and every disagreement between
 * them -- a `src/` layout, a namespace package, a re-export -- would surface
 * as a fact that exists in one arm and not the other, which is precisely the
 * shape of a real drift signal.  One authority, one convention, no silent
 * mismatches.  LibCST is the authority because it is the tool that names the
 * symbols the rest of the layer talks about.
 *
 * A CodeQL entity that lands in no known span is not dropped: the extractor
 * turns it into a Gap, so "we saw a call from somewhere we cannot name" stays
 * visible instead of becoming an absence.
 */

import python
private import semmle.python.dataflow.new.internal.DataFlowDispatch

/**
 * The symbols a patch changed, as (repo-relative file, first line, last line).
 *
 * One row per changed symbol, per arm.  Spans come from that arm's own LibCST
 * facts, so they are already correct for the patched line numbering.
 */
external predicate seedSpan(string file, int lo, int hi);

/**
 * The files LibCST actually analysed in this arm, repo-relative.
 *
 * Also data, for the same reason as the seeds -- and it keeps the two tools
 * looking at one universe.  CodeQL extracts everything under the source root,
 * including `tests/`, `docs/` and `asv_bench/`, which every profile skips.
 * Without this filter a Django run reports thousands of callers that LibCST
 * has no name for, and each one becomes a Gap: a blindness report so noisy
 * that the real blind spots stop being visible in it.
 */
external predicate analysedFile(string file);

/** A scope in a file both tools can see. */
predicate visible(Scope s) { analysedFile(s.getLocation().getFile().getRelativePath()) }

/**
 * Where a scope is anchored.
 *
 * CodeQL gives a `Function` a one-line location -- the `def` line, not the
 * body.  Checked on xarray: `where` at computation.py:1743 reports start 1743
 * and end 1743 for a function that runs to 1820.  So containment of a range
 * is the wrong test; the anchor line is the right one.  LibCST spans start
 * at the `def`/`class` line, NOT the decorator, so seed spans are widened to
 * the first decorator line (static_analysis/changes.py `seed_span`) and a
 * decorated function anchors inside its seed whichever line CodeQL reports.
 */
predicate anchor(Scope s, string file, int line) {
  file = s.getLocation().getFile().getRelativePath() and
  line = s.getLocation().getStartLine()
}

/** A scope the patch changed.  Lambdas and nested defs inside one count too. */
predicate seedScope(Scope s) {
  exists(string f, int lo, int hi, int line |
    anchor(s, f, line) and
    seedSpan(f, lo, hi) and
    line >= lo and
    line <= hi
  )
}

/** A module containing at least one changed symbol. */
predicate seedModule(Module m) {
  exists(string f | seedSpan(f, _, _) and m.getFile().getRelativePath() = f)
}

/**
 * One resolved call edge.
 *
 * `resolveCall` is the same predicate the modern dataflow stack uses to pick
 * call targets.  It lives under `internal/`, which is a real risk: a CodeQL
 * upgrade may move or rename it.  That risk is handled rather than ignored --
 * selfcheck.ql counts resolved calls database-wide, and the extractor turns a
 * zero count into an `absent` Gap.  A broken call graph must not be able to
 * present itself as a repository with no calls in it.
 */
predicate callEdge(Scope caller, Function target, CallNode call, string kind) {
  exists(CallType t |
    call.getScope() = caller and
    resolveCall(call, target, t) and
    // Rendered to a string here on purpose: CallType comes from a privately
    // imported internal module, so it cannot cross into a query file. The
    // string is also what ends up in the fact attributes, and it is stable
    // across CodeQL versions in a way the type is not.
    kind = t.toString()
  )
}

/** A call edge with at least one end inside the patch. */
predicate nearCall(Scope caller, Function target, CallNode call, string kind, string direction) {
  callEdge(caller, target, call, kind) and
  (
    seedScope(caller) and seedScope(target) and direction = "internal"
    or
    seedScope(caller) and not seedScope(target) and direction = "outbound"
    or
    seedScope(target) and not seedScope(caller) and direction = "inbound"
  )
}

/**
 * Names in Python's builtin namespace.
 *
 * These are NOT filtered out, and that is a deliberate reversal of the first
 * instinct.  On xarray-6461 the whole difference between the two patches is
 *
 *     gold:       getattr(x, "attrs", {})
 *     candidate:  attrs[1] if len(attrs) > 1 else {}
 *
 * so `getattr` present in one arm and absent in the other is exactly the
 * signal, and dropping builtin reads would delete it.  What the list does is
 * separate the informative ones from `True`, `False` and `None`, which appear
 * in every arm and cancel in the delta but pad the fact set.  Tagging beats
 * filtering: the evidence survives and the noise is labelled.
 *
 * Hardcoded rather than asked of CodeQL, because the only API that knows the
 * answer is the deprecated points-to library, whose own documentation warns
 * it "may lead to a degradation of performance".  The builtin namespace does
 * not move.
 */
predicate pythonBuiltin(string name) {
  name in [
      "abs", "aiter", "anext", "all", "any", "ascii", "bin", "bool", "breakpoint", "bytearray",
      "bytes", "callable", "chr", "classmethod", "compile", "complex", "delattr", "dict", "dir",
      "divmod", "enumerate", "eval", "exec", "filter", "float", "format", "frozenset", "getattr",
      "globals", "hasattr", "hash", "help", "hex", "id", "input", "int", "isinstance",
      "issubclass", "iter", "len", "list", "locals", "map", "max", "memoryview", "min", "next",
      "object", "oct", "open", "ord", "pow", "print", "property", "range", "repr", "reversed",
      "round", "set", "setattr", "slice", "sorted", "staticmethod", "str", "sum", "super",
      "tuple", "type", "vars", "zip", "True", "False", "None", "NotImplemented", "Ellipsis",
      "__debug__", "__import__", "__name__", "__file__", "__doc__",
      "ArithmeticError", "AssertionError", "AttributeError", "BaseException", "BufferError",
      "BytesWarning", "DeprecationWarning", "EOFError", "EnvironmentError", "Exception",
      "FileExistsError", "FileNotFoundError", "FloatingPointError", "FutureWarning",
      "GeneratorExit", "IOError", "ImportError", "ImportWarning", "IndentationError",
      "IndexError", "KeyError", "KeyboardInterrupt", "LookupError", "MemoryError",
      "NameError", "NotADirectoryError", "NotImplementedError", "OSError", "OverflowError",
      "PendingDeprecationWarning", "PermissionError", "RecursionError", "ReferenceError",
      "RuntimeError", "RuntimeWarning", "StopAsyncIteration", "StopIteration", "SyntaxError",
      "SyntaxWarning", "SystemError", "SystemExit", "TabError", "TimeoutError", "TypeError",
      "UnboundLocalError", "UnicodeDecodeError", "UnicodeEncodeError", "UnicodeError",
      "UnicodeWarning", "UserWarning", "ValueError", "Warning", "ZeroDivisionError"
    ]
}

/** `x.attr` written as a stable name, without line numbers. */
string attrPath(AttrNode a) {
  exists(NameNode n | n = a.getObject() and result = n.getId() + "." + a.getName())
  or
  not exists(NameNode n | n = a.getObject()) and result = "*." + a.getName()
}
