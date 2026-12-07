# Agree on a work plan

## When to use

Use when connecting a folder, changing a plan or clarifying a boundary. For each inspection or collection call, rebuild `access` from current permissions, even when resuming an active plan. If any descendant is denied, use exact permitted paths in read and share grants for that directory. Narrow those grants before the next request after a revocation. List metadata only where both metadata listing and disclosure are permitted.

## Inputs

The owner's goal, physical folder, domain, recipient, known facts and permitted inspection scope.

## Steps

1. Ask only about missing premises. Identify the decision to support, definitions, exclusions, intended recipient and the authority for access and business rules. Replay one unresolved boundary example in its intended use. For example, ask whether a voided transaction is excluded from a finance report and whether the same exclusion applies to a growth report. Preserve the respondent's words and the scope they confirm.
2. Distinguish permission to list names, read, share, write and access internal state. Gather source map metadata from user disclosures and permitted observations. For each source, record its ID, kind, local path or external locator, and whether it is available, metadata-only, denied or unverified. Include the owner, priority, proposed depth and exact destinations when known. Describe observed limits and the next check or export. Leave denied entries unopened. For a local metadata-only source, grant metadata listing only where allowed and keep the path outside the plan's entire read scope.
3. Propose sources and exact note and navigation targets. Reuse established paths and add only what is needed. For an empty folder propose minimal places for inputs, cards and navigation. Prioritize by relevance, availability and verification cost. For an important metric, identify the definition, premises, implementation evidence and rule owner. Approval of source access leaves the business rule open until its owner confirms it separately.
4. Run `preview-plan` with the proposed plan and source map. Show both, alongside the ID, fingerprint, changes, retention, actions and any migration details. Default to exact file paths. A trailing slash includes existing and future descendants. Ask for explicit consent to the displayed version. Preview any revision again, including a wider scope or a changed source map. Treat silence and suggestions as open items. Continue independent work within existing approval and current permissions. When coverage is partial, continue reads on permitted siblings and leave plan replacement and writes pending.

## Result

Record the interview date, respondent role, actual wording, boundary example, scope, allowed actions and open items. Once approved, pass the unchanged plan and source map to `approve` with the displayed fingerprint, the actual reply, respondent name, UTC time and `confirmed=true`. Return the ID and revision. Keep unapproved proposals pending.

## Verification

Compare the saved plan with the displayed version. Check for scope expansion and ensure the write targets leave sources untouched. Keep unavailable material and owner questions visible for the next authorized step.

## When to stop

Leave the affected proposal pending when the root or permissions are unclear, write destinations or storage need agreement, or the owner declines or has yet to confirm. Record what would let the work resume.
