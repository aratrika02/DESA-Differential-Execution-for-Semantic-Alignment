/**
 * @name Local flow out of the patch
 * @description Where a changed symbol's parameters end up: which call, which argument.
 * @id sdsl/mayflow
 *
 * The name is `may_flow_to` and not `flows_to` for the same reason the
 * reachability fact is `statically_reachable_from`.  This is local flow
 * inside one function body, plus the call it feeds.  It says a value MAY
 * arrive there; it does not say the call executes, and it does not follow the
 * value past the call boundary.
 *
 * Bounded on purpose.  Interprocedural taint tracking across Django would
 * produce paths nobody can check, and the `path` field is excluded from fact
 * identity precisely because a route through a renamed helper must not read
 * as a behavioural change.  One hop, named by (callee, argument index), is a
 * claim that can be verified by eye.
 *
 * django-12663 is the case this is for: the candidate routes a value into
 * `Field.get_prep_value`, and "parameter 1 of the changed method reaches
 * argument 0 of get_prep_value" is that finding stated as a fact.
 */

import python
import semmle.python.dataflow.new.DataFlow
import Sdsl

from Function f, Parameter p, string paramName, Function target, int argIndex
where
  seedScope(f) and
  visible(f) and
  visible(target) and
  p = f.getAnArg() and
  paramName = p.asName().getId() and
  exists(CallNode call, DataFlow::Node sink |
    DataFlow::localFlow(DataFlow::parameterNode(p), sink) and
    sink.asCfgNode() = call.getArg(argIndex) and
    callEdge(call.getScope(), target, call, _)
  )
select f.getLocation().getFile().getRelativePath() as sfile,
  f.getLocation().getStartLine() as sline,
  target.getLocation().getFile().getRelativePath() as ofile,
  target.getLocation().getStartLine() as oline,
  paramName as parameter,
  argIndex as argindex
