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

## Agree on the scope

1. Establish the domain, task, recipient and permissions. Start with `inspect`, `view=metadata`, empty read and write lists and `state=none`. If the folder is already configured, request permission to read state and use `state=read` once granted. Show visible names and types. Label any guesses about their purpose. Distinguish sources for definitions, implementation checks and owner decisions. Explain how to preserve explicit statements, logical consequences and open questions.
2. Run `preview-plan` before writing. Show the owner the exact returned plan, ID, `fingerprint` and `changes` from the previous plan. Explain depth, actions, version retention and navigation edits. List files and directories separately. Ask whether permission covers only named files or also future files in subdirectories. A trailing / includes future files. Default to specific files.
3. Wait for explicit consent to that exact version. Mentioning a file, granting access or requesting a refresh is insufficient. After any edit or conflict, run `preview-plan` again, show the changes and obtain fresh consent. Write nothing while waiting.
4. Send the same plan, displayed fingerprint and actual confirmation with `confirmed=true` to `approve`. Never invent consent. Check the returned `plan_id` against the displayed ID. Return the agreed scope, `plan_id` and `revision`. Leave sources untouched.
5. If collection is approved and analytics-collect is available, continue there with the same plan and current permissions. Otherwise hand over the saved plan and explain how to call analytics-collect for this folder with `plan_id`, resupply permissions and start with `inspect` in current mode. Do not claim collection is complete.
