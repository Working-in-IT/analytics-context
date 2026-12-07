---
name: analytics-review
description: Use to inspect open disputes in a local analytics knowledge base and record an explicit owner decision about which rule applies. Match equivalent requests in any language.
---

Before starting, read [Evidence and permissions](references/evidence.md), [Hand off a packet](references/handoff.md), and the [CLI reference](references/cli.md).

Reply in the user's language unless they request another. Write new knowledge in the workspace language unless the user specifies otherwise. If the workspace has no established language, use the user's language. Preserve exact quotes, confirmations, identifiers, protocol fields and verbatim outputs in their original form.

## Run the local CLI

On Windows use a separate local NTFS folder without sync or links. Close editors before writing. Start with `py -3 -X utf8 "<skill-directory>/scripts/ac.pyz" doctor` or use an installed Python 3.11+ with SQLite FTS5. Substitute the working interpreter with `-X utf8` for `python3` below. In PowerShell configure both streams for UTF-8 as described in references/cli.md. Give `--root` the full physical path. Preserve case and use / inside JSON. If an operation is refused, stop and retain the proposal for review. Native Windows testing is still pending.

On macOS first run `python3 "<skill-directory>/scripts/ac.pyz" doctor` without a root or input. Use the returned executable for subsequent commands. Each call also checks the runtime automatically. On `runtime_unavailable`, explain the requirements and leave the folder unchanged.

Run `python3 "<skill-directory>/scripts/ac.pyz" OP --root "<workspace-root>"`. Use the physical directory containing this SKILL.md and the authorized root. Replace OP with the operation. Supply one JSON object on stdin with current permissions in `access` on every operation. Stop if the installation is incomplete.

Set `access.recipient` to the CLI contract literal `workspace-owner`. Keep the actual role and purpose in the question. Build the grants from that recipient’s current permissions, using exact permitted paths and state access. The literal grants no additional access.

When asked whether similarly named or aliased metrics agree, read the
[review method index](references/library/index.json) and select the comparison
guide. Keep comparison read-only. For a consequential reporting-rule dispute
or a request to record an owner ruling, select the decision guide from that
index and follow the workflow below. If the requested source and action are
explicitly denied, respect that boundary without opening the guide.

## Review a decision

In the approval request, saved decision and final reply, explain consequences through formula meaning and scope. Do not calculate metrics, trends or differences. Leave calculations to the analyst. If a boundary has multiple readings, specify the uncertainty and how to test it. Never attribute unstated details to the owner.

Investigate technical gaps through new evidence and `uncertainty_update`. Agree on business rules separately. Request `scopes` before searching. For a packet-based answer run `check-answer` and independently check meaning.

Before requesting approval reconstruct explicit wording and its consequences using the evidence guide. Explain what is already settled. Ask only about the remaining choice. If the definition is clear but implementation unknown, name the required check. If they diverge, show the decision (`approved` within its scope), verified behavior (`implemented` within the check's scope) and consequences separately. Approval alone leaves technical gaps open.

Before using a file outside the saved scope or adding an action, run `preview-plan` as documented in the CLI reference. Show the full plan, changes, ID and fingerprint. Wait for separate explicit consent to this version. Pass exactly that plan and fingerprint to `approve`. A refresh request under existing permissions leaves the plan unchanged. Continue authorized work. When seeking a decision, you may present the amendment and the exact rule with its purpose in one message and ask for confirmation of both.

1. Request `pending`. Show the question, alternatives, accessible evidence, limitations and consequences. For inspection alone finish without changes. Full audits and register prioritization are planned for later.
2. New evidence alone leaves the question open. For an authorized update, inspect mappings via `inspect` and register separate evidence using `validate` and `apply` under the approved plan. Request `pending` again.
3. Ask which option the owner chooses, where it applies and for what purpose. Phrase the rule so replacing a widget preserves its meaning. Show exact wording and independent support. Ask the owner to confirm the rule, scope, primary purpose name and each equivalent name with identical boundaries. Include period and report where limiting. Never guess a year or broaden names. Separately show which implementation matches, how it was checked and what remains unknown. Without explicit confirmation leave the question open.
4. With write permission send `resolve` the revision from pending as `expected`, the plan, run, group and question IDs, `choice`, a `rule` with its own ID and text, `scope`, `applies_to`, `rule_evidence` and actual `confirmation`. Include confirmed alternative names as `purpose_aliases` and preserve their actual confirmation. Omit the field when there are none. Supply one rule evidence ID or an empty list if only the owner's reply supports the rule. Keep SQL, filters and their evidence with separate claims. Use `choice` to link the selected alternative for comparison.
5. If evidence mixes roles, stop and agree how to separate it. Never automatically remove links or reaffirm old decisions. On conflict reread changes, preserve manual edits and seek fresh approval for changed meaning.
6. Check the receipt, question state via `pending` and applicability in a fresh packet via `search` and `assemble`. Assemble without a purpose to see `packet.purposes`. Test selection by `purpose_id` and by confirmed name in `applies_to` in separate calls. Clarify on `ambiguous_purpose`. Return purpose, decision and rule IDs and report implementation verification separately. Retain the alternatives and their source locators, confirmation text, revision history and remaining limitations. To inspect another purpose or hand off to another reader, assemble a new packet with their access and intended use. Keep the question open when that use has no applicable decision.
