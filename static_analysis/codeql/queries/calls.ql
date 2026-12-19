/**
 * @name Calls touching the patch
 * @description Resolved call edges with at least one end inside a changed symbol.
 * @id sdsl/calls
 *
 * This is the query the whole CodeQL integration exists for.
 *
 * On django-14434 the static layer already says the two patches touch
 * disjoint symbols.  What it cannot say is HOW those symbols relate:
 * `_create_unique_sql` and `_index_columns` are disjoint names, and also
 * caller and callee of each other.  "The two patches touch different places"
 * and "one patch fixed the caller, the other fixed the callee" are very
 * different findings, and only the second one matches what the obligation
 * checker concluded by hand.
 *
 * Columns: sfile/sline identify the caller, ofile/oline the callee; every
 * other column becomes a fact attribute.
 */

import python
import Sdsl

from Scope caller, Function target, CallNode call, string ct, string dirn
where
  nearCall(caller, target, call, ct, dirn) and
  visible(caller) and
  visible(target)
select caller.getLocation().getFile().getRelativePath() as sfile,
  caller.getLocation().getStartLine() as sline,
  target.getLocation().getFile().getRelativePath() as ofile,
  target.getLocation().getStartLine() as oline,
  ct as calltype,
  dirn as calldirection
