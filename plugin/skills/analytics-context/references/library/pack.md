# Pack context for a recipient

## When to use

Use when a person or skill needs to continue a specific analytical task from
selected evidence. For an unsettled question, settle the scope first. For
unrelated work or a request that depends entirely on explicitly denied
material, do not open this guide or search for the denied material.

## Inputs

Use the exact question, scope and purpose, the recipient's current role and
grants, the versioned records already retrieved, an authorized delivery
channel, and any size or execution limit. Check grants for each fragment and
field, including dependencies, examples and attachments. A sender's access
does not establish the recipient's access. Exclude material with unknown
visibility.

## Procedure

1. Trace each candidate claim, decision and alternative to the allowed sources
   that support it. Keep exact source locations and revisions, applicable scope
   and use, verification date or validity window, and the limitations of that
   evidence. Keep relationships needed to reconstruct the reasoning. Carry
   conflicting values as distinct alternatives with their individual citations,
   applicability and consequences. Leave the choice open until an applicable
   decision is available.
2. Review every delivery surface, including structured records, Markdown,
   quotations, links and filenames, SQL projections, expressions, filters,
   join conditions and comments, and attached rows, headers and metadata.
   Remove restricted fields and values everywhere, including references and
   derived disclosures. Include sample SQL or rows only when the permitted
   projection preserves their described meaning. If removing a field changes
   the population, grain, calculation or evidence for a claim, withhold the
   affected example and claim. Explain the missing check in terms safe for the
   recipient. Do not copy raw input attachments automatically or run sample SQL.
3. Keep the indispensable claims, applicable alternatives, provenance, open
   questions and caveats together. When an approved budget method is
   available, use it for an explicit size limit. Otherwise omit optional
   material first, disclose how size was assessed and return insufficient
   budget if the required material cannot fit. Never claim a measured token
   count from a character estimate.
4. For a workspace-backed handoff, use the context skill's existing assembly
   and answer checks with the same question, scope, purpose and recipient
   grants. Compare the structured result with its rendered Markdown and
   verify meaning against the permitted sources. Reassemble with a safe
   selection if the result exposes restricted evidence. Withhold an unsafe
   result that cannot be reassembled. Preserve the complete unchanged safe
   response and its Markdown. Do not patch a core response by hand.
5. For a local document preview without a prepared workspace, use only
   directly granted sources and label the result as a preview. Record the
   checks that were performed and the ones that remain. If delivery and an
   independent reader are authorized, give the reader only the question and
   portable packet. Verify that the reader can recover the claims, sources,
   open choices and applicable limits without the original conversation.

## Output

Provide a readable packet with the question, recipient scope and purpose,
allowed claims and their statuses, visible sources and versions, applicable
decisions, unresolved alternatives, caveats, safe exclusions, and any expiry
or recheck date supported by the evidence. Include the permitted attachments
and their versions, or say what safe material is missing. For an authorized
local export, prefer portable Markdown and relative references to included
materials. The packet does not grant further access. File creation and
external delivery each require permission.

## When to stop

Provide a clearly partial packet when the allowed evidence supports only
part of the question. Withhold a claim when its remaining evidence does not
support it. Stop delivery when the minimum safe material is insufficient or
when the recipient or channel is unverified. Report the gap without exposing
restricted names, values, paths or existence. Report an untested handoff or
reader recovery as unverified.
