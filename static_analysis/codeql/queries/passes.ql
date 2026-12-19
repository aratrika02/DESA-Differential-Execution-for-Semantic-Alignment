/**
 * @name What produced each argument at a call touching the patch
 * @description For every argument of a seeded call, the expression the value was built from.
 * @id sdsl/passes
 *
 * WHY THIS EXISTS
 * ---------------
 * django-14434's gold patch changed
 *
 *     table = Table(model._meta.db_table, self.quote_name)
 *  -> table = model._meta.db_table
 *
 * and was invisible to every other fact kind. Same callee, same argument
 * position, same variable name at the call site, same set of names read --
 * `calls`, `reads`, `controls`, `may_flow_to`, `depends_on` and `reachable`
 * all produced an empty delta while the candidate's patch produced three rows.
 *
 * The change was in the VALUE, and nothing in the vocabulary described values.
 *
 * ARGUMENTS BACKWARD, NOT PARAMETERS FORWARD
 * ------------------------------------------
 * mayflow.ql asks "where does this parameter end up". That misses this case
 * twice over: in base the argument comes from a locally constructed `Table`,
 * which is no parameter at all, and in gold it comes from an attribute read
 * off `model`, which plain local flow will not cross.
 *
 * This asks the opposite question -- given an argument, what produced it --
 * and resolves the name one SSA step back to its assignment.
 *
 * Measured on the three django-14434 arms:
 *
 *     base       _create_unique_sql -> _index_columns arg0   Call:Table
 *                _create_index_sql  -> _index_columns arg0   Attribute:db_table
 *     gold       _create_unique_sql -> _index_columns arg0   Attribute:db_table
 *     candidate  _create_unique_sql -> _index_columns arg0   Call:Table
 *
 * The base rows state the bug: two callers disagree about argument 0. Gold
 * makes them agree; the candidate leaves the disagreement and absorbs it.
 *
 * WHY THE SHAPE IS COARSE
 * -----------------------
 * `Call:Table`, not `Table(model._meta.db_table, self.quote_name)`. The shape
 * goes into `attrs`, and attrs are part of fact identity -- so full
 * expression text would make every rename, every reordered argument and every
 * reformatting read as a behavioural change. Class of expression plus the one
 * name that identifies it is the most that can be carried without turning
 * identity back into source.
 *
 * LIMITS
 * ------
 * One assignment step back, within one function. A name assigned on two
 * branches yields one row per assignment, which is the honest answer rather
 * than a guess at which reaches the call.
 */

import python
import Sdsl

/** The class of an expression plus the single name that identifies it. */
string shape(Expr e) {
  result = "Call:" + e.(Call).getFunc().(Name).getId()
  or
  result = "Call:" + e.(Call).getFunc().(Attribute).getName()
  or
  // A call on something that is neither a plain name nor an attribute --
  // `factories[key]()`. Named rather than dropped: a value built by a call is
  // different from one read out of a variable, even when the callee is not
  // statically nameable.
  result = "Call:?" and
  exists(Call c | c = e and not c.getFunc() instanceof Name and not c.getFunc() instanceof Attribute)
  or
  result = "Attribute:" + e.(Attribute).getName()
  or
  result = "Name:" + e.(Name).getId()
  or
  result = "Str" and e instanceof StrConst
  or
  result = "Num" and e instanceof Num
  or
  // Named rather than lumped into Other, because both are shapes these
  // patches reach for. xarray-6461's candidate produced
  // `attrs[1] if len(attrs) > 1 else {}` -- a ternary wrapping a subscript --
  // where gold produced `getattr(x, "attrs", {})`, a call. "a value chosen by
  // a condition" and "a value read by position" are the two halves of that
  // finding, and `Other` would have erased both.
  result = "IfExp" and e instanceof IfExp
  or
  result = "Subscript" and e instanceof Subscript
  or
  result = "Other" and
  not e instanceof Call and
  not e instanceof Attribute and
  not e instanceof Name and
  not e instanceof StrConst and
  not e instanceof Num and
  not e instanceof IfExp and
  not e instanceof Subscript
}

/** Was this argument written as a name that some assignment defines? */
predicate assignedName(ControlFlowNode arg, Expr value) {
  exists(SsaVariable v, Assign a |
    arg = v.getAUse() and
    a.getATarget() = v.getDefinition().getNode() and
    value = a.getValue()
  )
}

/**
 * What produced the value at this argument.
 *
 * `direct ` marks an argument written inline rather than through a local --
 * a parameter passed straight through, or an expression built at the call
 * site. Keeping the distinction visible matters: `direct Name:table` in a
 * method that received `table` as a parameter is a pass-through, and a
 * pass-through becoming a construction is exactly the drift this kind exists
 * to catch.
 */
string originOf(ControlFlowNode arg) {
  exists(Expr value | assignedName(arg, value) and result = shape(value))
  or
  not assignedName(arg, _) and result = "direct " + shape(arg.getNode())
}

from CallNode call, Function target, int index, ControlFlowNode arg, string org
where
  nearCall(call.getScope(), target, call, _, _) and
  visible(call.getScope()) and
  visible(target) and
  arg = call.getArg(index) and
  org = originOf(arg)
select call.getScope().getLocation().getFile().getRelativePath() as sfile,
  call.getScope().getLocation().getStartLine() as sline,
  target.getLocation().getFile().getRelativePath() as ofile,
  target.getLocation().getStartLine() as oline,
  index as argindex,
  org as origin
