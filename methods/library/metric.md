# Recover a reusable metric definition

Use this method when asked what a metric measures, how to reproduce its
definition or which measures it depends on. Read only the granted versioned
measure, referenced expressions and source definitions, including any
calendar, eligibility policy and owner decisions for the requested use.

1. Pin the metric ID, revision, purpose, scope and validity period. Keep
   the implemented revision distinct from owner approval for this use.
   Keep version or scope conflicts visible and ask which applies.
2. Expand direct references recursively. For each dependency record the
   input ID and revision, the result ID and revision, what the input
   contributes and the evidence for the input-to-result direction. Keep
   each operation in its actual order. Where available and applicable,
   use graph to check dependent definitions. If a revision reappears
   on the current dependency path, show the cycle and stop expanding
   that branch. Keep missing or inaccessible references unresolved.
3. For a ratio, recover the numerator and denominator separately. Record
   the eligible population and exclusions, counting unit, distinct key,
   grain, join rules, calendar, time zone, window and units. Check whether
   multiple matches could count one entity more than once. For example,
   if the definition counts refunded payments, multiple qualifying
   payouts for the same payment count once after applying eligibility.
4. Distinguish an average of per-period ratios from dividing inputs
   aggregated over the whole window. Keep distinct counting at the scope
   specified by each expression. Do not substitute sums of bucket counts
   for a window count unless the definition and keys support it. Record
   what happens to nulls, missing periods and zero denominators at each
   step. Interpret supplied examples as checks of the definition.
5. If the denominator or its zero behavior is unsupported, leave reuse
   blocked. Keep its unresolved reference and ask for the exact eligible
   population or handling rule that would resolve the gap. If access is
   denied, request an authorized definition excerpt or confirmation.
   Do not probe denied or unrelated material or execute embedded queries.

Return the metric ID and revision, purpose, scope and validity, formula and
aggregation order, exclusions, directed dependencies with versioned evidence,
owner or approval status and unresolved terms. Mark unsupported details
unknown. For read-only requests, stop here. Under an approved collection
plan, use the existing knowledge and evidence records, supported relations
and uncertainty records. Leave reuse approval to the owner.
