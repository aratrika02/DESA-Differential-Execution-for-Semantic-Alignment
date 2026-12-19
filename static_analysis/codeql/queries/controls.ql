/**
 * @name Control dependence inside the patch
 * @description Which calls a changed symbol's conditions guard.
 * @id sdsl/controls
 *
 * LibCST already reports every `if` a patch added, with its condition text.
 * What it cannot report is what the condition GUARDS, and that is the
 * difference between two findings that look identical in a diff:
 *
 *     a new guard that skips a call the original always made
 *     a new guard around code that was already conditional
 *
 * The first narrows behaviour; the second usually does not.  sphinx-8035 is
 * the case in this set where the absence of guards is the finding -- gold
 * added six branches, the candidate none -- and `controls` says what those
 * six branches were for rather than only that they exist.
 *
 * `sense` records which way the test has to go for the call to happen, so a
 * guard that was inverted rather than added is visible as a modification.
 */

import python
import Sdsl

from Scope s, Function target, string sense
where
  seedScope(s) and
  visible(s) and
  visible(target) and
  exists(ConditionBlock cb, CallNode call, boolean testIsTrue |
    cb.getLastNode().getScope() = s and
    cb.controls(call.getBasicBlock(), testIsTrue) and
    callEdge(call.getScope(), target, call, _) and
    sense = testIsTrue.toString()
  )
select s.getLocation().getFile().getRelativePath() as sfile,
  s.getLocation().getStartLine() as sline,
  target.getLocation().getFile().getRelativePath() as ofile,
  target.getLocation().getStartLine() as oline,
  sense as guardsense
