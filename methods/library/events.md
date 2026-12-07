# Map event meaning and journey coverage

Use this guide to explain what an event establishes or to map which journey
steps can be observed. Start with the requested steps, platforms and time range.
Use only permitted contracts, tracking specifications, schemas, emitter or
consumer excerpts, and event, transport or receipt observations.

1. For each step, identify the scoped contract version, platform, channel,
   producer, exact trigger and change to the business object. Cite the emitter
   branch when available. Label contract definitions and observed
   implementation separately. A precursor such as an authorization hold
   provides evidence of the hold. A successful capture can establish a charge
   when the applicable contract defines it that way.
2. Keep the business object key, logical event ID and delivery or attempt ID
   separate. Check the versioned deduplication rule and its platform and
   producer scope. Multiple transitions can share one object key. If the
   contract says retries reuse an event ID, retain each attempt and associate
   those attempts with the same logical event. Keep unverified ID semantics
   open. Record each timestamp's meaning and basis, distinguishing event,
   publication, transport and receipt time where available.
3. For each platform and version, compare required payload fields and linkage
   keys with observed values. Record where a missing or unobserved key prevents
   linking a journey step to an object. Preserve supported observations for
   other platforms and bound every inference to the supplied evidence.
4. Trace evidence for publication, transport attempts and consumer receipt or
   processing independently. Cite each observed stage and consumer. A transport
   record can support an attempt. Receipt needs applicable consumer-side
   evidence, and completeness needs reconciliation across the covered stream.
   Leave absent or denied evidence unresolved and identify the next permitted
   check. Continue with independent observations under the current grant.

Return an event dictionary and a journey coverage matrix in the response.
For each entry give the step, event name, platform, version, channel, producer,
trigger, object and identifiers, payload requirements, time basis, consumers
and receipt status, evidence and gaps. Mark unavailable details explicitly.
For a read-only request stop with this response. For collection record supported
claims and unresolved gaps through the collect skill's approved plan. Stop
dependent work when required evidence is denied or missing. Any new source
requires the applicable grant before use.
