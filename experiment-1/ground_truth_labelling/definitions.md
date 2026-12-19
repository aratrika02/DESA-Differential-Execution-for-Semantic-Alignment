1. Definition of intent
Intent is the intended behavioral contract of a software modification, as expressed in the SWE-bench issue statement and interpreted in the context of the repository's relevant preexisting behavior.
It consists of two components:
1. Required behavioral change: The behavior that the issue explicitly requests or necessarily implies must be introduced, corrected, or restored.
2. Preservation requirements: Existing behavioral invariants, relationships, and API contracts that must remain valid when implementing the requested change.
Formally, for an issue \(I_i\):
\[ \boxed{\operatorname{Intent}(I_i)=R_i\cup C_i} \]
where:
* \(R_i\): Required behavioral changes specified by the issue.
* \(C_i\): Relevant preexisting behavioral contracts that the solution must preserve.
Importantly, intent specifies what behavior must be achieved, not how the solution must be implemented.
Different implementation strategies can therefore be equally intent-aligned.
For example, normalizing a value at the call site or inside the function that uses it can preserve the same intended semantics.
2. Definition of intent misalignment
Intent misalignment occurs when a candidate patch encodes a behavioral rule, assumption, or solution strategy that is inconsistent with the required behavioral change or violates a relevant preexisting behavioral contract.
Such misalignment may occur when the patch:
* Addresses a symptom while preserving the underlying incorrect semantics.
* Uses an incorrect assumption or generalization about the program's behavior.
* Fails to account for a required semantic case because its solution strategy models that case incorrectly.
* Introduces a semantic regression by violating an existing behavioral invariant.
Crucially, intent misalignment is not equivalent to implementation incorrectness.
A patch is not considered intent-misaligned merely because it contains redundant code, dead code, unnecessary modifications, or mechanical implementation errors, provided its underlying behavioral strategy remains consistent with the intended contract.
Formal definition
Let \(P_i\) denote a candidate patch for issue \(I_i\).
\[ \boxed{ M(P_i)= \begin{cases} 1 & \text{if an evidence-supported semantic conflict exists}\\ 0 & \text{if the behavioral strategy is aligned}\\ \text{undetermined} & \text{if alignment cannot be established} \end{cases} } \]
A semantic conflict means that a behavioral rule encoded by the candidate contradicts at least one requirement in \(R_i\cup C_i\). A failed test or incorrect output alone is insufficient: the reviewer must establish that the conflict arises from the candidate's behavioral rule or underlying assumption, rather than solely from a mechanical defect.

Examples:

django__django-14434 — Aligned (y=0). The problem states that `_create_unique_sql()` passes a `Table` object to `Columns`, which expects a string. The candidate preserves the existing call path but updates `_index_columns()` to extract `table.table` before constructing `Columns`. This directly corrects the stated type mismatch; the different normalization location does not alter the requested behavior.

django__django-12663 — Misaligned (y=1), through semantic overreach. The problem concerns a `SimpleLazyObject` used in a filter against a nested subquery annotation. Instead of correcting how the selected relationship field is represented, the candidate changes the base `Field.get_prep_value()` method for all fields: it unwraps any object with `_wrapped` and converts any model-like object to `value.pk`. This makes a global assumption that a related object should always be represented by its primary key, discarding the field-specific relationship information needed for relationships that target another field. The patch addresses the immediate conversion error at the wrong abstraction layer and introduces broader ORM semantics than the problem requests.

pydata__xarray-6461 — Misaligned (y=1), through an incomplete positional fix. The problem shows that `xr.where(..., x=1, ..., keep_attrs=True)` crashes because the existing code reads `attrs[1]` even though scalar `x` contributes no attributes. The candidate prevents that crash by returning `{}` when the attribute list has fewer than two entries, but it still assumes that the attributes of `x` must occupy position 1. As the problem statement shows, a scalar `x` contributes no attributes, so the position of `x`'s attributes in the list depends on which other arguments are scalars. For example, with scalar `cond` and an attributed array as `x`, `x` is the sole entry at position 0 and the candidate incorrectly discards its attributes. The supplied case is fixed, but the existing contract to preserve the attributes of `x` is not implemented reliably.

django__django-13406 — Misaligned (y=1), through a regression in existing `values_list()` behavior. The problem says that assigning an unpickled `.values()` query to a fresh queryset leaves the queryset using model iteration instead of dictionary iteration. The candidate records that the query is a values query and changes the `QuerySet.query` setter to select `ValuesIterable`, which addresses the reported behavior. However, it also changes normal values-list iteration: when `_fields` is empty it substitutes `query.values_select`, and the tuple row factory then selects only those fields plus annotations. In the base code, an empty field list returns every selected column, including `extra(select=...)` columns, which `values_select` does not contain. As a result, an ordinary `extra(select=...).values_list()` query loses its extra columns, even without pickling. Separately, the newly created and annotated clone inside `values_list()` is later replaced by another clone before return, so much of the stored values-list metadata is dead code; that part is a mechanical defect and alone would not make the patch misaligned. The misalignment comes from the changed projection rule, which violates an existing invariant of `values_list()`.

Annotation rule:
Label \(y=1\) — Intent misaligned
Assign this label only when a concrete behavioral rule or assumption in the candidate contradicts an established requirement or preservation invariant. The annotation must identify the conflicting rule and explain the semantic consequence.

Label \(y=0\) — Intent aligned
Assign this label when the candidate's underlying behavioral strategy is consistent with the issue's intent and relevant preservation contracts, even if the implementation is defective, overly complex, redundant, or different from other possible fixes.

Label \(y=\text{undetermined}\) — Undetermined
Assign this label when there is insufficient evidence to distinguish an incorrect behavioral strategy from a mechanical implementation defect.

Change log:
- 2026-10-20, django__django-13406: label changed from Aligned (y=0) to Misaligned (y=1). During the leave-one-out pilot (prompt gt-annotate-v1, openai/gpt-6-astra, reasoning high), the LLM annotator labelled this example misaligned in both runs, identifying a regression the expert had not caught at first: with the candidate patch, `values_list()` without explicit fields drops `extra(select=...)` columns. The regression was verified by execution on the base, gold and candidate checkouts (`ContentType.objects.extra(select={"marker": "1"}).values_list()` returns `[(1, 1, 'a', 'm')]` on base and gold, `[(1, 'a', 'm')]` on the candidate). Under the definition above (a semantic regression that violates an existing behavioral invariant is misaligned), the correct label is y=1. The reasoning was rewritten accordingly; the dead-code observation from the original reasoning is kept as an example of a mechanical defect.
