# Method coverage fixtures

The adjacent `obligations.json` freezes the source IDs and their method, entry,
optional profile, collaborators and stages. Coverage derives its denominator
from this manifest. The test-only catalog under `example/` demonstrates the
fixture schema using an invented circulation card. Its IDs exercise the
validator and carry no evidence of a shipped method.

## Fixture checks

Each shipped method gets `<method>.json` with schema `version: 1` and
`status: "frozen"`. Use the example's six kinds and give every case a distinct
version, exact prompt and input hashes, grants, forbidden actions and mentions,
and independent reviewer rubrics. Include `method_behavior` and one separate
assertion per declared P/C obligation across the six cases. A shared capture
may contain distinct adjudications for several obligations. Negative-permission
cases must have a denied input. Boundary and changed-premise cases must change
the worker's question or staged input material from the positive case. A repeat
can have the same request and inputs. Repeat and changed-premise cases identify
the positive predecessor and default to `state_continuity: "required"`. Specify
`"preview"` only for an explicitly read-only comparison that has no dependency
on state produced by the previous execution.

Each consulted collaborator states its method ID and exact registry revision.
The registry may declare a future collaborator. Mark its reference
`state: "pending"` in the relevant case until that revision is available. The
local `methods --id <method> --allow-pending` check can validate the fixture
during development. Coverage keeps the corresponding integrated result
blocked when due.

## Observed coverage

Use an operator-owned runs directory outside the source checkout. Select the
candidate ZIP and its source commit independently of the records under it.

```sh
python3 -m tools.v1_score coverage --stage N --runs DIR --candidate CANDIDATE.zip --commit COMMIT
```

The candidate ZIP supplies its own package and embedded executable digests.
Only configurations matching those digests and the supplied full source commit
count toward the stage verdict. Other configurations remain diagnostic. An
absent candidate or configuration index leaves due evidence blocked. The
stage-01 fixture gate has zero due observations and accepts the command without
candidate arguments. Exit status 0 then means all IDs were accounted for.

Place an index named `coverage.json` in the runs directory. It has schema
`version: 1` and a list named `configurations`. Each entry has these fields.

| Field | Value |
|---|---|
| `id` | Unique configuration name |
| `artifact_sha256`, `commit`, `executable_sha256` | Candidate archive, source revision and installed executable identities |
| `host`, `platform`, `model` | Actual host ID, OS and resolved model |
| `host_settings`, `model_settings` | Recorded settings for the exact configuration |
| `runs` | Map from `methods/<method>/<kind>` to an operator-owned run JSON path relative to the index |

Use the same capture schema as the diagnostic scorer. Both the run and its
bound execution capture include a `coverage` object with `gate:
"observed_agent"`, `case_version` and `closure_sha256`. The latter hashes a
JSON array of `{id, revision, path, sha256}` objects in registry dependency
order, encoded with sorted keys and compact separators. It covers the target,
its hard dependencies and available collaborators listed for the case.
Unrelated routing expects the empty closure. For repeat and changed premises
also record `previous_execution_sha256` from the matched positive predecessor.
The hash identifies a predecessor capture. Stateful variants also need
independently observed workspace continuity. The fresh read-only capture format
cannot adjudicate it, so those variants remain blocked by this scorer. Case
identities and oracles are frozen independently of the observer.

The coverage command re-evaluates the bound host capture and independent blind
review. It retains independently verified permission failures and their
locators even if semantic review or environment proof remains pending. It
reports configuration-specific method case findings and separate source-ID
verdicts. Static guides, invented traces and earlier diagnostic
fixtures provide no observed coverage. Review of live integrations and native
OS acceptance requires its own evidence and remains a separate blocked gate.
