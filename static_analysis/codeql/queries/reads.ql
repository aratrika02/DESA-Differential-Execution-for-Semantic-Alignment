/**
 * @name Reads inside the patch
 * @description State a changed symbol reads: attribute loads and global name loads.
 * @id sdsl/reads
 *
 * Radius 1, outbound only.  What a changed symbol READS is a property of that
 * symbol; who reads the symbol is a call or a reachability question and is
 * answered by those queries instead.
 *
 * The object is named `receiver.attribute` rather than just `attribute`,
 * because `self.attrs` and `x.attrs` are different reads and collapsing them
 * would make a retargeted read look like no change at all.  When the receiver
 * is not a plain name it becomes `*`, which is honest about what was seen
 * without inventing a name for an expression.
 *
 * No line numbers anywhere in the output beyond the anchor columns: attributes
 * are part of fact identity, and identity must exclude anything that moves.
 */

import python
import Sdsl

/** Something a scope reads, as a stable name. */
predicate readsName(Scope s, string name, string form) {
  exists(AttrNode a |
    a.getScope() = s and
    a.isLoad() and
    name = attrPath(a) and
    form = "attribute"
  )
  or
  exists(NameNode n |
    n.getScope() = s and
    n.isLoad() and
    n.isGlobal() and
    name = n.getId() and
    (
      pythonBuiltin(name) and form = "builtin"
      or
      not pythonBuiltin(name) and form = "global"
    )
  )
}

from Scope s, string name, string form
where seedScope(s) and visible(s) and readsName(s, name, form)
select s.getLocation().getFile().getRelativePath() as sfile,
  s.getLocation().getStartLine() as sline,
  name as oname,
  form as readform
