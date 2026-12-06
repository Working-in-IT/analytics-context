# Agree on a work plan

## When to use

Use when connecting a folder or changing a plan. For work within an active plan, resupply current permissions.

## Inputs

The owner's goal, physical folder, domain, recipient and permitted inspection scope.

## Steps

1. Ask what decision the material should support, which definitions matter, who approves them and what to exclude. Ask only about gaps.
2. Distinguish permission to list names, read, share, write and access internal state. First show the authorized listing. If separately allowed to read and show whole files, examine available contents lists and descriptions in the new folder. Ask about folders whose purpose remains unclear.
3. Propose depth, sources, exclusions and exact targets for additions and navigation. Explain priorities by relevance, availability and verification cost. Reuse existing structure and propose focused additions for gaps. For an empty folder propose minimal space for inputs, cards and navigation. For inaccessible sources describe a suitable local export. Show mappings, permitted actions and completion criteria.
   For an important metric identify where to find the rule, premises for deductions, a code version or export for testing implementation and who can choose the rule. Keep gaps visible. Consent to collection settles none of these questions.
4. Explain internal changes, retention of superseded versions and who can read the folder directly. Run `preview-plan` without writing. Show the full returned plan, changes, ID and `fingerprint`. List files and directories separately. Explain that directory scope includes future files in subfolders. Default to exact file paths. Request explicit consent. Keep the narrower displayed plan if the reply grants broader permissions. Show any revision again before seeking consent.

## Result

Once approved, pass the unchanged plan to `approve` with the same `fingerprint`. Include `confirmed=true`, respondent name, UTC time and actual reply in `confirmation`. Return the ID and revision.

## Verification

Compare the saved plan with the displayed version. Check for permission expansion and ensure no target touches sources.

## When to stop

Leave the proposal in the conversation if permissions are missing, the root is ambiguous, storage or changes lack agreement, or the owner declines or has yet to reply.
