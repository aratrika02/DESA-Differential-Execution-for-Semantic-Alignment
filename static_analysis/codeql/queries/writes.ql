/**
 * @name Writes inside the patch
 * @description State a changed symbol writes: attribute stores and global name stores.
 * @id sdsl/writes
 *
 * The mirror of reads.ql, and the more interesting half for drift: a fix that
 * mutates state the original never touched is a scope difference you can see
 * without running anything.  django-12663's candidate reaches into
 * `Field.get_prep_value`, and a write that appears in one arm and not the
 * other is the shape that finding takes in this vocabulary.
 */

import python
import Sdsl

/** Something a scope writes, as a stable name. */
predicate writesName(Scope s, string name, string form) {
  exists(AttrNode a |
    a.getScope() = s and
    a.isStore() and
    name = attrPath(a) and
    form = "attribute"
  )
  or
  exists(NameNode n |
    n.getScope() = s and
    n.isStore() and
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
where seedScope(s) and visible(s) and writesName(s, name, form)
select s.getLocation().getFile().getRelativePath() as sfile,
  s.getLocation().getStartLine() as sline,
  name as oname,
  form as writeform
