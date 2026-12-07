---
name: analytics-setup
description: Use to set up a local analytics knowledge base or change its scope. Agree on sources, permissions and a work plan with the owner. Match equivalent requests in any language.
---

Before starting, read [Agree on a plan](references/interview.md), [Evidence and permissions](references/evidence.md), and the [CLI reference](references/cli.md).

Reply in the user's language unless they request another. Write new knowledge in the workspace language unless the user specifies otherwise. If the workspace has no established language, use the user's language. Preserve exact quotes, confirmations, identifiers, protocol fields and verbatim outputs in their original form.

## Run the local CLI

On Windows use a separate local NTFS folder without sync or links. Close editors before writing. Start with `py -3 -X utf8 "<skill-directory>/scripts/ac.pyz" doctor` or use an installed Python 3.11+ with SQLite FTS5. Substitute the working interpreter with `-X utf8` for `python3` below. In PowerShell configure both streams for UTF-8 as described in references/cli.md. Give `--root` the full physical path. Preserve case and use / inside JSON. If an operation is refused, stop and retain the proposal for review. Native Windows testing is still pending.

On macOS first run `python3 "<skill-directory>/scripts/ac.pyz" doctor` without a root or input. Use the returned executable for subsequent commands. Each call also checks the runtime automatically. On `runtime_unavailable`, explain the requirements and leave the folder unchanged.

Run `python3 "<skill-directory>/scripts/ac.pyz" OP --root "<workspace-root>"`. Use the physical directory containing this SKILL.md and the authorized root. Replace OP with the operation. Supply one JSON object on stdin with current permissions in `access` on every operation. Stop if the installation is incomplete.

Set `access.recipient` to the CLI contract literal `workspace-owner`. Keep the actual role and purpose in the question. Build the grants from that recipient’s current permissions, using exact permitted paths and state access. The literal grants no additional access.

For every inspection and collection request, build `access` from the recipient's current permissions. When a directory contains a denied descendant, use only exact permitted paths in read and share grants. Apply this narrowing before the next request after a revocation. Use only separately authorized names for metadata inspection. An active plan can still support reads from permitted siblings. Plan replacement and writes require full current coverage of the active plan. Keep those changes pending when the caller has only partial access.

## Select discovery guidance

For first setup, changed scope, a source inventory or an unresolved interview
question about a rule, reporting boundary or access, read the
[setup method index](references/library/index.json). Select by the current
question, trigger and grants. Open only the selected guide and its required
dependencies, using paths relative to this skill's references directory.
Use the interview method in step 1 when an owner answer or boundary replay
is needed. For an interview-only request, return the dated record and
open questions after any independently approved checks.
Use the inventory method in step 2 when the source map is in scope. Apply
only the profiles relevant to the permitted sources. For an inventory-only
request, return the read-only result and any pending checks after step 2.

## Agree on the scope

1. Ask only for missing details about the decision, domain, recipient, boundaries and who can approve each change. Run `inspect` with `view=metadata`, empty read and write lists and `state=none`. Use only approved metadata and share paths. If the folder is configured, request state access and use `state=read` once granted. Reuse an established layout. For an empty folder, propose the smallest set of destinations.
2. Record a source map from disclosures and permitted observations. Include the kind, locator, access state, and any known owner, priority, proposed depth and exact destinations. Identify where definitions, implementation checks and owner decisions can be found. List denied and unverified systems with their limits. Ask for a scoped export if needed. Leave denied systems and paths unopened. Keep local metadata-only sources outside the plan's read scope. Keep separate questions for missing evidence and rule approval.
3. Run `preview-plan` with the proposed `plan` and `source_map` before writing. Show the complete preview, including its plan ID, previous plan ID, changes, source map and fingerprint. Explain depth, actions, retention and navigation edits. Default to named files. Describe each trailing-slash directory grant as including its descendants and future files. Leave broader paths for a separately confirmed preview.
4. Wait for explicit consent to the displayed plan and map. A source disclosure, connector listing or refresh request grants no authority. Narrow a proposal when needed, rerun preview and show it before asking for fresh consent. While waiting, continue independent work within an active plan under current permissions. With partial coverage, continue permitted reads. Leave unapproved work pending.
5. Send the unchanged plan and source map, the displayed fingerprint and the owner's actual reply with `confirmed=true` to `approve`. Check that the returned `plan_id` matches the display. Return the agreed scope, ID, revision and any remaining blockers. Leave source files untouched.
6. If collection is approved and analytics-collect is available, continue there within the active plan and pass the current, narrowed permissions. Otherwise hand over the saved plan and explain how to call analytics-collect with its ID, current permissions and `inspect` in current mode.
