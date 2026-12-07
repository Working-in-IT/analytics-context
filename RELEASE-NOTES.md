# Analytics Context 1.0.0-alpha.1

This alpha is for evaluation on disposable or backed-up workspaces. It ships four skills and the first 16 methods planned for 1.0. They cover source discovery, scope, event and SQL analysis, lineage to BI, metric definitions, evidence, decisions, retrieval and handoff.

## What was checked

- **Trace a saved BI metric.** In a synthetic shop, the workflow traced refund data from payment operations and event delivery through SQL and a saved widget. It distinguished a retried delivery from distinct refund operations and explained why the join inflated the widget denominator. The two valid definitions gave 50% by payment count and 16.67% by value. The saved widget returned 10% on the same inputs.
- **Preserve uncertainty when inputs are missing.** With an incomplete export and a cached widget, both tested Codex models retained the two definitions and withheld a conclusion about the current widget and the actual rate.
- **Share after an approved write.** On macOS, the CLI produced a restricted handoff from saved state. Fresh Sol and Astra chats received only the permitted packet and sources. Both kept the business choice open. The restricted tests excluded an operator-only widget record and verified that the workspace remained unchanged during reading.
- **Repeat and hand off.** An exact replay returned `unchanged`. A new chat recovered the saved note after a Sol write. The reverse transfer used an explicit skill prompt and pinned Astra on the write turn.
- **Read and upgrade a copy of an older workspace.** Automated tests exercise the pinned public 0.6.1 executable alongside the candidate. The workflow preserves source bytes and requires approval to activate the new workspace format.

The model observations above use synthetic data and were recorded before this version was assigned to the same runtime behavior. Installation, runtime version and packaging checks apply to the alpha ZIP itself.

## Known limits

- Human blind review and complete host traces are pending. The formal behavior checks for this stage remain open. In a weekly payment-rate scenario, Astra explained the alternatives but did not ask which reporting purpose applied. Natural routing and formal previews can vary by model and run.
- macOS is the tested platform. Native Windows writes, recovery and transfers between macOS and Windows await verification. The supplied Windows backend targets local NTFS. Linux is unsupported for workspace writes. Claude Code has not been tested.
- Checks used local synthetic evidence. They did not contact live warehouse or BI systems or verify a running dashboard. Review consequences and confirm the business definition with the owner before relying on an answer.

## Install for evaluation

1. Compare the SHA-256 of `analytics-context-1.0.0-alpha.1.zip` with `SHA256SUMS`. Extract the ZIP to a directory you can keep.
2. Use a separate Codex profile and run these commands from the extracted directory.

   ```sh
   codex plugin marketplace add .
   codex plugin add analytics-context@analytics-context-local
   codex plugin list
   python3 ac.pyz doctor
   ```

3. Check that `doctor` reports `1.0.0-alpha.1`. Start a new chat in a disposable folder. See “Try it in an empty folder” in the repository README for a complete example.

Before upgrading an existing workspace, close all clients and copy the whole folder, including `.analytics-context/`. Keep the backup and update all readers and writers before approving a write. Approval can activate format 3, which the 0.6.1 CLI cannot use for current inspection or writes. To roll back, restore the matching closed workspace backup with its previous plugin version. See “Move an existing workspace to format 3” in `docs/cli.md`.
