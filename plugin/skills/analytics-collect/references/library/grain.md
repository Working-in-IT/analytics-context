# Determine what one row represents

Use this guide when a question depends on a dataset's unit of observation or
on fields that identify each row. Begin with the intended use and the current
grants. Use only permitted descriptions, schema, build or write logic and
bounded observations. Capture the source version, partitions, time window
and filters where known. Mark unknown scope and versions explicitly.

1. State the proposed row meaning in business terms, such as an entity,
   event, line item, snapshot or version. Trace what creates and updates a
   row using permitted documentation or implementation. Separate the source's
   description of the grain from verified write behavior.
2. Check candidate keys separately within the same slice. Look for each
   component's missing values and group by each candidate to find duplicates.
   Report the number of rows checked, missing key components and duplicate
   groups, with permitted examples. Two distinct lines for one order disprove
   the order key alone. Test the order-line pair independently and retain it
   as a candidate only if it is complete and unique in the checked slice.
3. Check minimality by testing whether removing a component admits nulls or
   duplicates. Where supported, examine whether a partition, event time or
   version distinguishes repeat observations. A generated row identifier can
   establish technical uniqueness in a slice. Semantic grain requires evidence
   of what causes a row to be created or retained. If multiple business keys
   tie in one sample and write behavior is unknown, leave the grain unresolved.
4. State what could change the conclusion. Specify read-only checks for
   nulls, duplicate groups and repeated keys within and across appropriate
   historical partitions and versions. Ask for the scope, update, snapshot or
   backfill policy needed to interpret the results. Use an authorized read-only
   analyst where appropriate. A local sample grant does not cover wider access.

Return the row definition or unresolved candidates with citations, confidence,
and a key comparison listing the check expression, observed scope, missing
values, duplicate groups and counterexamples. Keep conclusions tied to the
version and slice observed. When evidence is missing or denied, stop the
dependent inference and report the next permitted check. For explicit read-only
work, stop after reporting. For knowledge collection, follow the collect
skill's approved plan to record supported claims and unresolved conditions.
