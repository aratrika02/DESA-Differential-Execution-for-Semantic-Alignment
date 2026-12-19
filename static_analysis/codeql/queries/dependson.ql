/**
 * @name Imports of the changed modules
 * @description Which modules a file containing a changed symbol imports.
 * @id sdsl/dependson
 *
 * The cheapest of the seven, and the one most likely to be dismissed as
 * trivial.  It is here because a patch that reaches for a new import is
 * making a claim about where the fix belongs, and that claim is visible
 * before any dataflow runs.  A candidate that adds `import warnings` to emit
 * a deprecation, or pulls in a module gold never touches, has widened the
 * fix's dependency surface -- a scope difference, deterministic and free.
 *
 * Module-level, not symbol-level: an import statement's effect is on the
 * module, and attributing it to whichever function happens to enclose it
 * would invent a precision the fact does not have.
 */

import python
import Sdsl

from Module m, string imported
where
  seedModule(m) and
  analysedFile(m.getFile().getRelativePath()) and
  exists(ImportExpr ie |
    ie.getEnclosingModule() = m and
    imported = ie.getImportedModuleName()
  )
select m.getFile().getRelativePath() as sfile, 1 as sline, imported as oname
