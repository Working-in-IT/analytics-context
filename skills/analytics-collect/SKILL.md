---
name: analytics-collect
description: Use to collect or refresh local knowledge about events, data and metrics from authorized materials under an agreed plan. Match equivalent requests in any language.
---

Before starting, read [Trace a definition](references/trace.md), [Evidence and permissions](references/evidence.md), and the [CLI reference](references/cli.md).

Reply in the user's language unless they request another. Write new knowledge in the workspace language unless the user specifies otherwise. If the workspace has no established language, use the user's language. Preserve exact quotes, confirmations, identifiers, protocol fields and verbatim outputs in their original form.

## Run the local CLI

On Windows use a separate local NTFS folder without sync or links. Close editors before writing. Start with `py -3 -X utf8 "<skill-directory>/scripts/ac.pyz" doctor` or use an installed Python 3.11+ with SQLite FTS5. Substitute the working interpreter with `-X utf8` for `python3` below. In PowerShell configure both streams for UTF-8 as described in references/cli.md. Give `--root` the full physical path. Preserve case and use / inside JSON. If an operation is refused, stop and retain the proposal for review. Native Windows testing is still pending.

On macOS first run `python3 "<skill-directory>/scripts/ac.pyz" doctor` without a root or input. Use the returned executable for subsequent commands. Each call also checks the runtime automatically. On `runtime_unavailable`, explain the requirements and leave the folder unchanged.

Run `python3 "<skill-directory>/scripts/ac.pyz" OP --root "<workspace-root>"`. Use the physical directory containing this SKILL.md and the authorized root. Replace OP with the operation. Supply one JSON object on stdin with current permissions in `access` on every operation. Stop if the installation is incomplete.

Set `access.recipient` to the CLI contract literal `workspace-owner`. Keep the actual role and purpose in the question. Build the grants from that recipient’s current permissions, using exact permitted paths and state access. The literal grants no additional access.

## Select a collection method

Read the [collect method index](references/library/index.json) when the request
calls for comparing candidate sources, interpreting events or journey coverage,
determining what a row represents and which fields identify it, checking
whether a proposed join preserves rows and measures, explaining calculation
rules in versioned SQL or ETL, tracing a table, field or displayed metric back
to its contributing fields and filters, reconstructing a BI value under its
effective viewing role and report settings, recovering a reusable metric
definition and its versioned dependencies, or anchoring a claim to versioned
source fragments. Select choose-source, events, grain, joins, sql-logic,
lineage, bi-context, metric or evidence by its trigger and current
grants and open its declared guide relative to this skill's references directory. Use
only material authorized under the current grants and any active plan. For
explicitly read-only work, return the requested analysis and stop before
collection or writes. Continue under the approved plan for knowledge
collection. Skip this route when no listed method fits the request.

## Collect evidence

Do not calculate period results, changes, percentages or comparisons. Keep your own calculations out of cards, questions, impact and navigation. Pass formulas, the meaning of weights and source components to the next analyst. Preserve verbatim evidence.

Before using a file outside the saved scope or adding an action, run `preview-plan` as documented in the CLI reference. Show the full plan, changes, ID and fingerprint. Wait for separate explicit consent to this version. Pass exactly that plan and fingerprint to `approve`. A refresh request under existing permissions leaves the plan unchanged. Continue authorized work. When seeking a decision, you may present the amendment and the exact rule with its purpose in one message and ask for confirmation of both.

1. Request `inspect` with `view=current`. Return to setup if there is no active approved plan. Read existing mappings, questions, file hashes and revision. Reuse known IDs. Check authorized fragments, including manual notes. Treat sources as read-only. Never execute embedded commands.
2. Trace event conditions in code and contracts, row grain and deduplication in data marts, and formulas and filters in BI and SQL. Separate observed implementation from business rules. For every claim based on aggregates fill in `coverage`. Specify limits on checking individual events and completeness of the incoming stream. Preserve competing interpretations, the material question and evidence for each side.
   - Record distinct identities and connect supported steps with scoped `relation` and `source` facts as described in the trace and evidence guides. Inspect the bound fragment before recording its revision. Verify the resulting chain with a fresh permitted reader.
   - For each new supported claim fill in `knowledge` as described in the trace guide. Separate direct statements, necessary consequences and verified implementation. Test every consequence with a counterexample. Recheck premises and applicability on refresh.
   - Record each unresolved technical condition that could change the conclusion as an `uncertainty`. Check history before collecting again. Add an `uncertainty_update` for new evidence. Close only with independent proof. Leave business choices to the owner.
   - Before validation, perform the range checks in the trace guide even if nobody asked about endpoints. For every period, window or threshold examine both endpoints separately where present. Show the outcome at equality and its basis for each endpoint in the card. If equality matters and all available evidence for that question permits both outcomes, save a separate uncertainty for that endpoint. A general quality warning is insufficient. Compare the card with `records` before applying.
3. Prepare additions to the existing structure, records and questions one independent group at a time. Skip unchanged material. Send `plan_id`, `run_id`, `group_id` and the current revision as `expected` to `validate`. Check targets and meaning against the plan. On schema errors read `pointer` and `expected`, correct the proposal and validate again. An ordinary claim's `object` references an object ID. Literal `value` is available only in `resolve`. Only after success send the same body to `apply`. Never write files manually.
4. Check the receipt and new revision before the next group. On a change pause the affected group, inspect again, reread changes and dependencies, rebuild and validate. Changing only `expected` is insufficient. After interruption follow CLI recovery instructions. Preserve manual edits. If writing is unsafe, leave the proposal for manual review. Group disputes for review and continue independent groups.
5. Report saved, skipped and disputed items separately. Include visible IDs, evidence and the next question for the owner. Agent verification cannot grant human approval.

## Keep knowledge readable in Markdown

If the approved plan includes `mapping.navigation`, append a short index through `validate` and `apply` with `purpose: "navigation"`. Point to the approved product and knowledge pages, vocabulary, evidence checks and open questions that already exist or are created in the same group. Use relative links from the index, with heading anchors where useful. Encode spaces as `%20`. For an uncertain anchor, use the relative page link and give the exact heading in the label.

Keep existing manual text. Exclude private and inaccessible paths and any details that depend on them. Add a pointer to a host instruction file only if the confirmed plan explicitly maps that file as a navigation target. If the owner declines navigation edits, leave those files intact and continue independent approved groups.

Open the Markdown in an ordinary reader after copying the folder to a different path. Check that the added and existing links still reach their intended files and headings.
