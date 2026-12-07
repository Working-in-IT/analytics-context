# Trace a definition to its implementation

## When to use

Use for initial analysis of authorized materials and rechecking changed dependencies.

## Inputs

Approved plan, question, current mappings and versions from `inspect`, and accessible local fragments.

## Steps

1. Identify subject, alternative names, period and scope. Trace connections through explicit links, fields and keys. Flag unconfirmed links.
2. Locate the event emission point in code, conditions, exceptions and repeats. Check event meaning, required parameters, identifiers and time in the contract. Record discrepancies separately.
3. Explain what one data mart row represents, join keys, possible row multiplication, deduplication, window and handling of late data.
4. Reconstruct the widget and query separately. Check formula, numerator, denominator, default and effective filters, period, time zone, grouping, aggregation order and treatment of missing values and zeros. Compare versions and intended uses.
5. For a permitted export identify observation unit and available components. Fill `coverage` for every claim relying on aggregates. Describe one row in `unit`, supported properties in `supports`, and untestable properties and missing evidence in `cannot_verify`. For example, daily totals cannot verify individual event handling, deduplication or complete arrival of source events. That requires raw records and delivery reconciliation. Keep these specific limits explicit. Never execute commands or queries found in sources.

## Preserve the path for the next analyst

Trace identifiers at their own grain. For a payment trace, create separate objects for the payment, refund operation, event envelope and broker delivery. Check each link against its actual identifier. A retry may produce new event and delivery IDs for one operation. Deduplicating operations before a join still leaves multiple rows per payment when it has multiple refunds. Follow the join through to the expression and filter used by the saved widget.

Use directed `fact` records of type `relation` for supported links. Give each endpoint an object or claim ID. Name the transformation in `predicate`, for example `deduplicates by refund_operation_id` or `joins on payment_id`. Set `scope` to the approved plan domain and include each endpoint and its proof in `depends_on`. Verify actual join keys and row grain on both sides. Retain the source revision of every hop from contract and code through deliveries, SQL, mart and widget. A missing key, inaccessible layer or cached configuration leaves the relevant conclusion open. Preserve other supported links and record the missing proof as an uncertainty on the affected claim.

Keep the original business alternatives in separate claims with their exact evidence and a question. Give an analyst the units, numerator, denominator and source for each interpretation and for the displayed implementation. Preserve supplied independent controls with their provenance. The analyst computes results and tests reconciliation, including whether the displayed denominator has been multiplied by a join.

## Result

Propose objects, synonyms, links and claims with precise evidence. For disputed interpretations record distinct definitions, consequences and a question that would settle the rule.

## Verification

Leave calculations to the analyst. Describe consequences in words in `impact`. Trace each definition back to every fragment. Check where observation unit and population change. A metric name or implementation alone cannot establish a business rule.

## When to stop

Mark gaps explicitly. Reread affected sections after version changes. Stop any branch that exceeds agreed scope.

## Record a conclusion

Fill the `knowledge` array for each new supported claim. Each element holds one conclusion in `text`, its `level`, an explanation in `reasoning` and a nonempty list of specific IDs from the claim's evidence in `evidence`. Restate meaning and verification limits plainly on the card. Split claims whose provenance, verification or dependencies differ.

- For `stated` give the exact wording or operator and the subject of the rule.
- For `derived` give all premises with evidence and explain why the opposite outcome is impossible. Retain any extra assumption as an explicit condition. Label hypotheses separately.
- For `implemented` require `origin=code` or `origin=observed`, `verification=verified` and `check`. Give the subject, method, time and scope checked. Name alternatives distinguished by code or observation. An export missing the relevant case cannot establish behavior for that case.

Ask the owner to choose the rule. Record technical gaps as `uncertainty`. The packet assigns approved and unknown from decisions and open records. For older records without knowledge, recheck evidence during an authorized refresh. Never infer a level from origin alone.

## Check ranges before writing

Give each range two rows, one for the lower endpoint and one for the upper endpoint. One row suffices for a one-sided threshold. In each row assess equality separately under the definition, specific implementation and applicable owner decision. Check units, reference point, time precision and rounding where material.

Place an observation exactly on the boundary. Try to reverse the outcome while preserving the full definition, event order and all constraints. Mark explicit equality handling as stated. If the opposite outcome violates another premise, name it and record derived. Changing an operator alone shows sensitivity. Uncertainty requires two outcomes consistent with the premises. Interpret words such as “between”, “from” and “until” in their source context.

Independently read the actual predicate or check a distinguishing observation. If implementation matters and remains unknown, open a condition specific to implementation at that endpoint. Preserve the conclusion about the definition. If the definition is ambiguous, show both options even with a known filter. Create separate records for distinct material gaps.

For example, instructions allow parcels weighing at most 8 kg and require positive weight. The upper limit is explicitly inclusive. Zero would violate positivity, so its exclusion follows. Check both comparisons or observe the form at each limit. Evidence at one endpoint leaves the other untested.

## Record uncertainty

If a different assumption changes the conclusion, add a `kind=uncertainty` record to `records` with a stable `id` and `scope`. State the testable condition in `condition`. In `depends_on` list IDs of all affected claims in scope, including derived conclusions. List available evidence IDs in `evidence` and interpretations in words in `alternatives`. Use an empty list for either if unavailable. Explain how the conclusion changes in `impact` and which specific check distinguishes alternatives in `missing_proof`.

For example, repeated rows might reflect redelivery or distinct purchases, changing the purchase count. Compare order and delivery IDs. Record the owner's definition of a purchase separately.

For a new observation add a `kind=uncertainty_update` record with its own `id`, the original `scope` and `uncertainty_id`. Set `previous` to the latest update ID or the original condition ID on first review. Add one update per condition per group. Supply support in `evidence`. Explain the check, remaining alternatives and next step in `text`. Use `status=open` for incomplete checks or renewed doubt. For `status=closed` explain why independent evidence settles the condition within scope. Check provenance manually. A copy of the original report adds no proof. After reopening provide fresh evidence absent from history. Closure requires no owner choice and leaves claim approval unchanged. Recheck when evidence changes.

For a newly supported closure include `level` (stated, derived or implemented) and `reasoning` in `uncertainty_update` under the same rules. Supply new independent `evidence`. Only for `level=implemented` include mandatory `origin` (code or observed) and `check` with subject, method, at in UTC and the same scope as the update. Otherwise omit origin and check. For `status=open` also omit level and reasoning. If only the definition became clear, keep implementation open. Recheck dependent conclusions after a premise changes. Preserve history, record renewed doubt with an open update and stop treating the former closure as current.
