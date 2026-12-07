# Check join preservation

Use this method when deciding whether a proposed join preserves the rows and
measures needed for a specific analysis. Use granted source descriptions,
bounded samples and counts, or observations returned by an authorized
read-only analyst.

1. State the intended use and output grain. Record each input grain, join type,
   key components and predicates. Confirm which side must retain rows, which
   measures must retain their values and at what grain, expected cardinality,
   coverage and amount tolerances, and the maximum output rows or pairs.
2. Align the slices before comparing. Record the timestamp on each side, UTC or
   the required time zone, window bounds and their inclusivity, filters, and
   any as-of validity rule or tie breaker. Keep outer-side filters in their
   approved position so that unmatched rows are preserved where required.
3. Count multiplicity by join key on each side and separate missing keys.
   Use the proposed null semantics and estimate matching pairs by summing
   the products of left and right key counts. Include retained unmatched rows
   when budgeting an outer join. With more restrictive predicates, use a
   conservative bound unless approved evidence supports a tighter estimate.
   Report unexpected repeated keys and stop before expansion if the estimate
   exceeds the approved budget or cannot establish compliance. Request a
   narrower read-only slice or approved scoped counts.
4. Compare input and output grain, match counts and measures with exact or
   approved tolerances. Report unmatched keys and row counts separately for
   each side using the same predicates and null treatment as the join.
   Keep missing keys separate from populated keys with no match. Check
   retained rows and deltas both at the required grain and in total to
   expose offsetting errors. Where a single left row matches multiple right
   rows, trace how its measure is repeated in a direct sum.
5. Where authorized at the required output grain, preaggregate the many side
   by the join key or use the agreed temporal rule. Define which detail and
   measures the change preserves. Re-estimate pairs and retest row coverage
   and measures against the same baselines and tolerances. Report right-side
   exceptions that a left join or aggregation would hide. Approve only the
   use whose required checks pass.

Return a verdict for each proposed use with the sources and slice, predicates,
expected and observed multiplicity, pair estimate and budget, coverage on
both sides, measure deltas, exceptions and retest status. Distinguish evidence
from estimates and bound conclusions to the observed slice. Missing or denied
inputs and an unchecked budget leave preservation unverified. Use permitted
evidence for partial findings and describe the minimum missing check. The
plugin does not run warehouse queries or claim their results. For an explicitly
read-only request, return findings without changing workspace state.
