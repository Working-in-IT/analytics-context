# Explain calculation logic from SQL

Use this method to explain a calculation in product terms or compare rule
variants. Start with the intended use and granted SQL or ETL revisions,
dialect, parameter values, field definitions and available function bodies.
Use supplied examples or authorized read-only observations to test the
interpretation.

1. Identify each source revision, effective period, dialect and relevant
   configuration or parameters. Use the versions effective for the question.
   Preserve earlier and newer definitions with their evidence. Record any
   missing binding or version that prevents a historical interpretation.
2. Follow the stages in dependency order, including upstream views and named
   expressions that affect the result. For each stage explain input and output
   grain, joins and cardinality, population filters, missing values,
   deduplication, window boundaries and tie breakers, and aggregation.
   Where relevant, trace incremental loads, overwrite conditions and how
   reprocessing can alter historical results.
3. Link the product interpretation to the exact material clauses and fields.
   Separate the population from the counting unit. For example, a payment
   filter selects payment rows, while a distinct count of buyer identifiers
   counts each eligible buyer once even with several qualifying payments.
   Explain how the dialect handles nulls and any other semantics that change
   inclusion or contribution.
4. Compare versions at the same intended grain and parameters wherever the
   evidence permits. List shared logic and each differing predicate, scope or
   formula with its version. Preserve each version's population and exclusions,
   including complete status sets. Trace a distinguishing row or entity through
   the stages and show what each rule contributes on the bounded example.
   Keep the reported scope explicit if an authorized analysis uses a subset.
5. Mark missing logic at the stage where it matters. An unavailable eligibility
   function leaves the affected eligibility and aggregate unresolved. Repeated
   references establish usage only. Explain the visible preconditions and
   request the matching function definition or authorized observations that
   would resolve the condition. Apply the same rule to unknown inputs,
   parameters, grants or dialect semantics.

Return the intended use, stage explanations and candidate rules with exact
source revisions and clauses, population, unit, formula, exclusions, shared
logic, distinguishing examples and unresolved effects. Separate conclusions
from source inspection and evidence of actual runtime behavior. Stop before
executing supplied SQL or ETL. Use the granted material for partial findings
when access or evidence is missing. For explicitly read-only work, return
the explanation without changing workspace state.
