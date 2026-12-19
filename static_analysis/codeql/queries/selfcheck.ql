/**
 * @name Analysis self-check
 * @description Database-wide counts, so "no facts" can be told from "no analysis".
 * @id sdsl/selfcheck
 *
 * WHY THIS QUERY EXISTS
 * ---------------------
 * `resolveCall` lives under `internal/` in the CodeQL Python pack.  If an
 * upgrade moves it, or the extractor silently fails on a repository, the
 * calls query returns zero rows -- which is indistinguishable from a
 * repository whose changed symbols call nothing.
 *
 * That is the exact failure this project already learned to fear twice: a
 * profile whose package_roots matched nothing reported a clean run with zero
 * facts, and an unverified `--repo` produced a perfect fabricated drift
 * signal.  Both were silent.
 *
 * So the extractor asks the database a question it knows the answer to.  A
 * Python repository has calls in it.  If `resolved_calls` comes back zero,
 * the call graph is unavailable and every calls fact is an `absent` Gap, not
 * an absence.
 *
 * Takes no seeds: it is about the database, not about the patch.
 */

import python
private import semmle.python.dataflow.new.internal.DataFlowDispatch

select count(File f | f.getExtension() = "py") as py_files,
  count(Function f) as functions,
  count(CallNode c | resolveCall(c, _, _)) as resolved_calls,
  count(CallNode c) as all_calls
