/**
 * @name Static reachability of the patch
 * @description Functions from which a changed symbol can be reached, up to depth 3.
 * @id sdsl/reachable
 *
 * NEVER `reachable_from`.  What this finds is a path in the call graph CodeQL
 * was able to model -- not proof that the code executes.  Python's
 * decorators, dynamic dispatch, registration and monkey-patching all make the
 * stronger claim false, and the weaker one is still useful.
 *
 * Depth is capped at 3.  The cap is not a performance compromise, it is what
 * makes the fact comparable: an uncapped closure over Django reports most of
 * the ORM for any seed, so gold and candidate would both be "reachable from
 * everything" and the comparison would carry no information.  At depth 3 the
 * count is a blast-radius measure -- sphinx-8035's candidate broke 188 tests,
 * and a candidate whose changed symbol sits under many more entry points than
 * gold's is the visible form of that.
 *
 * `distance` is the shortest depth found, so a caller that reaches a seed by
 * two routes is one fact, not two.
 */

import python
import Sdsl

/** One resolved call edge between scopes, ignoring the call site. */
predicate callsScope(Scope caller, Function target) {
  exists(CallNode call | callEdge(caller, target, call, _))
}

/** `caller` reaches `seed` in `d` steps, for d in [1..3]. */
predicate reaches(Scope caller, Function seed, int d) {
  seedScope(seed) and callsScope(caller, seed) and d = 1
  or
  exists(Scope mid, int prev |
    reaches(mid, seed, prev) and
    prev < 3 and
    d = prev + 1 and
    callsScope(caller, mid.(Function))
  )
}

from Scope caller, Function seed, int dist
where
  visible(caller) and
  visible(seed) and
  caller != seed and
  dist = min(int d | reaches(caller, seed, d))
// Subject is the SEED, object is the caller: the fact reads
// "<seed> is statically reachable from <caller>", so the subject must be the
// thing the patch changed. Emitting it the other way round would produce a
// fact set whose subjects are mostly symbols neither patch touched.
select seed.getLocation().getFile().getRelativePath() as sfile,
  seed.getLocation().getStartLine() as sline,
  caller.getLocation().getFile().getRelativePath() as ofile,
  caller.getLocation().getStartLine() as oline,
  dist as distance
