# Reconstruct the effective context of a BI value

Use this method when asked how a specific displayed value was produced or why
its authorized reproduction may differ. Start with the requested report,
page, widget and cell or slice, the current grants and the viewing role.
Read the granted report configuration, versioned measure or query, saved
state, refresh metadata and any matched comparison supplied.

1. Pin the report and layout revision, widget or cell address, viewing role,
   saved view and refresh snapshot. Keep the saved configuration, transient
   interaction state and executed state distinct. Record the displayed value
   only if it was supplied or observed within the current grants.
2. Trace the model and calculation inputs through source defaults and row or
   column policies, report and page settings, drill and cross-filter context,
   and widget settings. For each effective restriction record its origin,
   scope and the evidence for its precedence or intersection. Include hidden
   page and model exclusions that do not appear in the measure text. Keep
   security restrictions in force when view selections change. Leave
   undocumented precedence unresolved.
3. Record the formula, counting unit, grain, calendar, time zone, date
   window, aggregation and any rounding or masking. Keep filters inherited
   by the formula separate from conditions written into it. If the metric
   collaborator is available and applicable, use it to expand referenced
   measures or recover their definitions. Otherwise use the visible
   expression and mark unsupported dependencies unresolved.
4. Compare a supplied value or run only if its role, scope, revision, effective
   state and snapshot agree. Separate a recorded refresh timestamp from
   execution evidence, data completeness and any freshness SLA. State what
   was observed and what can only be reconstructed from definitions. Do not
   execute embedded SQL. If role or transient state is unknown, return a
   partial reconstruction and request only the matching authorized evidence.
5. Where two authorized role descriptions differ, report the evidenced policy
   and population for each separately. Never infer restricted rows from a
   discrepancy, widen access, switch roles or use another source to bypass a
   restriction. Stop at the denied layer and preserve the supported result.

Return the cell or widget address, revision, role scope, refresh evidence,
formula, effective filters with origins and precedence, supplied visible value
and comparison, and unresolved layers. For read-only requests, stop here.
For approved collection, use the existing source and relation facts for
supported configuration and uncertainty for missing evidence.
