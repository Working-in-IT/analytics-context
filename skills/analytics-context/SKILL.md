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

Set `access.recipient` to the CLI contract literal `workspace-owner`. Keep the actual role and purpose in the question. Build the grants from that recipient’s current permissions, using exact permitted paths and state access. The literal grants no additional access.

## Frame the analytical question

For a new analytical question or a change that leaves its scope unresolved,
read the [context method index](references/library/index.json). Select scope
by its trigger and current grants, then open its declared guide using paths
relative to this skill's references directory. Apply it before retrieving
results. For a scope-only request, return the read-only question record after
framing it. Retrieve evidence only for settled parts of the question that
the recipient can access. Skip this route for unrelated requests and
lookups with settled scope.

For a settled analytical lookup within the recipient's grants, select retrieve
from the [context method index](references/library/index.json). Open its
declared guide before searching or selecting evidence for the handoff. Skip
retrieve for unrelated requests and requests that depend entirely on explicitly
denied access.

## Prepare a read-only handoff

For a settled question that needs recipient-scoped delivery, select pack from
the [context method index](references/library/index.json). Open its declared
guide before selecting material for the packet. Skip pack for lookup-only work,
unrelated requests and requests that depend entirely on explicitly denied
access. For an explicitly read-only document preview without a prepared
workspace, apply the guide to the granted files. Use the CLI path below for
workspace-backed handoffs.

1. Clarify the question, scope, intended use and recipient. Use the recipient's current permissions. Work locally without writes. If asked for live verification, explain that the prototype cannot do it. Never run SQL or connect to external systems.
2. Call `scopes` with an empty operation body `{}`. Choose a visible scope by meaning and clarify if several fit. Use its exact ID. Run `search` by term and scope, trying synonyms if needed. Compare match reasons, relationships, freshness and meaning. Clarify material ambiguity or retain alternatives. Never invent IDs.
3. Call `assemble` with the IDs, question and scope. Compare `packet.purposes`, including aliases, with the intended use. If meaning and boundaries match unambiguously, assemble again with the listed `purpose_id`. A confirmed name in `applies_to` also works. Use the same selector in `check-answer`. When ambiguous, show options and leave the choice open. Assemble a separate packet with the recipient's current permissions for each other purpose. When the purpose is missing or unmatched, present each authorized definition with its applicable conditions and explain what remains open. If the intended report or decision would change which definition applies, ask which report or decision the answer is for and leave the choice open pending the reply. Similar names alone cannot justify transferring a rule. Never supplement the packet by reading the folder directly.
4. Use `packet.knowledge` to distinguish direct statements, necessary consequences, verified implementation, applicable decisions and specific gaps. Retain established conclusions even when implementation is unknown. Check applicability and shared fragment references. Include `coverage` limits in your own explanation, including whether aggregates allow checking individual events. Pass formulas and evidence on to the analyst for calculation.
5. Before delivery run `check-answer` following the handoff guide. Copy each record exactly into a separate conclusion. Fix errors. Even with `text_match=exact`, perform the independent meaning check in the guide. Determine whether the evidence supports, contradicts or fails to settle each paraphrased point. Correct the wording and restore omissions. Never claim software verified your paraphrase. For each open condition give alternatives, impact and the missing check. If verification is unavailable, say so and withhold confirmation.
6. Deliver the complete JSON response and its exact Markdown as instructed. Separately explain what is known, what remains open and how the choice affects the conclusion. Preserve the status, issues and caveats for `partial`. In a multilingual response, quote the located source verbatim and use the reader's language for the surrounding explanation.
