# Inventory analytics sources

Use this method during setup, when scope or permissions change, or when the
owner asks which sources can support an analytical decision. Use the current
question, product boundary, recipient and grants. Start with owner-supplied
descriptions, exact permitted local files and available connection metadata.

## Build the inventory

1. Confirm which source names the recipient may see and which contents they
   may read. Start with the narrowest granted path or connection scope. When a
   descendant is denied, use exact permitted paths. A grant for one folder
   carries no authority over siblings. Observe metadata only when both the
   listing and disclosure are permitted.
2. Keep the evidence for a source separate from the source it describes. A
   readable guide or exported catalog listing is an available local input.
   Classify each described source as available within an observed scope,
   metadata-only, denied, or unverified. Present these states distinctly. Mark
   unprobed capabilities and missing evidence explicitly. A listed system
   without a working connection stays unverified. Mark a known refusal as
   denied and leave the underlying access and contents unverified.
3. Apply only the relevant profiles below. Record the locator and revision of
   the evidence, the access checked and its observation time when known.
   Include limits and related sources. Retain distinct IDs for different
   environments, deployments and widgets. Mark missing fields unknown.
4. Prioritize by relevance to the decision, decision risk and the cost of the
   next verification. Where a guide defines the domain and a catalog points to
   the likely data, read the granted guide first and propose a targeted check
   of the highest-impact table. Distinguish what can proceed locally from what
   requires new access, evidence or a rule owner's decision.

## Source profiles

- **Data.** Capture the catalog, schema, asset and environment, data or
  freshness owner, freshness target or observation, and lineage entry point.
  Keep equal table names in different environments distinct. Metadata access
  leaves row access and actual freshness open. Apply this profile to datasets,
  transformations and SQL history.
- **Code.** Link the service, repository, revision, entry point and
  responsible team. Distinguish reported deployments by version and
  environment. A local checkout establishes only what was observed in that
  checkout. Production behavior needs deployment or runtime evidence.
- **BI.** Record the workspace, report, widget, semantic model and visibility.
  Preserve separate filters and defaults for widgets that share a model.
  Record what a screenshot or listing actually shows. Leave hidden settings
  and effective audience access unverified when evidence is missing.
- **Events.** Record the producer, topic or event, contract version, consumer
  and retention. Keep retention targets distinct from observed retention.
  Distinguish producer-side evidence from receipt by a consumer. Delivery
  and completeness remain open without appropriate logs.
- **Knowledge.** Record dated documents, decisions and relevant messages
  with their locators and responsible roles. Distinguish questions,
  proposals, owner decisions and shipped changes. Use provided excerpts
  within scope. Leave outreach and conversation exports for separate consent.

## Show the result and stop at the current grant

Return the source ID, type, owner, path or locator, access state, access
checked, observation time, limitations and dependencies. Include the
priority, next check, proposed depth and exact destination when known, and
identify any approval needed. For a plan preview, map the supported fields
to the existing source map. Report check time, evidence, limitations,
dependencies and proposed approval scope alongside it.

If a catalog or warehouse is unavailable or denied, offer a narrowly scoped
export from an authorized owner or leave an open verification question.
Describe optional connection setup as a separate proposal. Continue safe
work with independent inputs. Stop at a missing grant, an out-of-scope
locator or a recipient disclosure limit. Leave denied sources unopened.
Keep credentials out of the inventory. Wait for authorization before new
access, adapter work, collection, edits or external actions. An inventory
request can end with the read-only summary.
