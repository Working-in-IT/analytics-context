---
name: analytics-context
description: Use to retrieve local analytics knowledge for a question and hand definitions, evidence and unresolved questions to a person or another skill. Match equivalent requests in any language.
---

Before starting, read [Hand off a packet](references/handoff.md), [Evidence and permissions](references/evidence.md), and the [CLI reference](references/cli.md).

Reply in the user's language unless they request another. Write new knowledge in the workspace language unless the user specifies otherwise. If the workspace has no established language, use the user's language. Preserve exact quotes, confirmations, identifiers, protocol fields and verbatim outputs in their original form.

## Run the local CLI

On Windows use a separate local NTFS folder without sync or links. Close editors before writing. Start with `py -3 -X utf8 "<skill-directory>/scripts/ac.pyz" doctor` or use an installed Python 3.11+ with SQLite FTS5. Substitute the working interpreter with `-X utf8` for `python3` below. In PowerShell configure both streams for UTF-8 as described in references/cli.md. Give `--root` the full physical path. Preserve case and use / inside JSON. If an operation is refused, stop and retain the proposal for review. Native Windows testing is still pending.

On macOS first run `python3 "<skill-directory>/scripts/ac.pyz" doctor` without a root or input. Use the returned executable for subsequent commands. Each call also checks the runtime automatically. On `runtime_unavailable`, explain the requirements and leave the folder unchanged.

Run `python3 "<skill-directory>/scripts/ac.pyz" OP --root "<workspace-root>"`. Use the physical directory containing this SKILL.md and the authorized root. Replace OP with the operation. Supply one JSON object on stdin with current permissions in `access` on every operation. Stop if the installation is incomplete.

## Prepare a read-only handoff

1. Clarify the question, scope, intended use and recipient. Use the recipient's current permissions. Work locally without writes. If asked for live verification, explain that the prototype cannot do it. Never run SQL or connect to external systems.
2. Call `scopes` with an empty operation body `{}`. Choose a visible scope by meaning and clarify if several fit. Use its exact ID. Run `search` by term and scope, trying synonyms if needed. Compare match reasons, relationships, freshness and meaning. Clarify material ambiguity or retain alternatives. Never invent IDs.
3. Call `assemble` with the IDs, question and scope. Compare `packet.purposes`, including aliases, with the intended use. If meaning and boundaries match unambiguously, assemble again with the listed `purpose_id`. A confirmed name in `applies_to` also works. Use the same selector in `check-answer`. When ambiguous, show options and leave the choice open. Assemble a separate packet for each other purpose. Similar names alone cannot justify transferring a rule. Never supplement the packet by reading the folder directly.
4. Use `packet.knowledge` to distinguish direct statements, necessary consequences, verified implementation, applicable decisions and specific gaps. Retain established conclusions even when implementation is unknown. Check applicability and shared fragment references. Include `coverage` limits in your own explanation, including whether aggregates allow checking individual events. Pass formulas and evidence on to the analyst for calculation.
5. Before delivery run `check-answer` following the handoff guide. Copy each record exactly into a separate conclusion. Fix errors. Even with `text_match=exact`, perform the independent meaning check in the guide. Determine whether the evidence supports, contradicts or fails to settle each paraphrased point. Correct the wording and restore omissions. Never claim software verified your paraphrase. For each open condition give alternatives, impact and the missing check. If verification is unavailable, say so and withhold confirmation.
6. Deliver the complete JSON response and its exact Markdown as instructed. Separately explain what is known, what remains open and how the choice affects the conclusion. Preserve caveats for `partial`.
