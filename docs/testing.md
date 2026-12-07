# Isolated Analytics Context trials

Run these commands from the source checkout. Keep the trial lab in a private, physical directory outside the checkout, cloud sync and test discovery. Use a disposable workspace and local install for each case, variant, model and comparison arm.

## Prepare a trial

Use a trusted release ZIP. Verify its SHA-256 against the selected release before preparing. The frozen 0.6.1 baseline ZIP has SHA-256 `204181c912fdec75427655477a31e3b48144fcae9f6a1c435f382b53c9270919` and source commit `8e0b78b5a41730c0c5e099bc09d3eb604211e2ba`. Record the corresponding identities for the candidate.

Set `PACKAGE` to the verified ZIP and `LAB` to the private physical directory. On macOS, use `pwd -P` inside the lab to obtain its physical path.

```sh
python3 -m tools.v1_trial prepare --bundle "$PACKAGE" --case shop-refunds --work "$LAB/base-sol-shop"
```

Other case IDs are `shop-limited`, `weekly-purpose`, `library-loans` and `library-no-key`. Use `--variant first-run-refusal` with `shop-refunds`, or `--variant missing-purpose` or `--variant growth-reader` with `weekly-purpose`. Omit the variant for the default profile.

The command prints JSON with physical paths, the case binding and the package identity. It creates four sibling directories under the new `--work` path.

| Directory | Contents |
| --- | --- |
| `installation` | Validated local marketplace and package |
| `workspace` | Only files in the selected input grant |
| `evidence` | Frozen prompt, prepared request with role and paths, measured source manifest and preparation metadata |
| `codex-home` | Empty directory for the isolated Codex profile and plugin cache |

The runner only stages local files. The operator controls the environment, installation, sign-in, prompts and approvals. Use a new work path for every attempt, including a retry after an interrupted preparation. The runner also accepts an extracted trusted bundle. In that case it reports a directory manifest hash over sorted relative paths and file digests. Preserve the matching verified ZIP identity for a scored run.

## Verify the client and permissions

Use the reported `codex-home` as `CODEX_HOME` and the reported `installation` as the working directory. Apply the [local marketplace install steps](../README.md#install-from-zip) in that environment. Check `codex plugin marketplace list` for exactly the isolated local marketplace and its physical path. Record plugin version, installed runtime digests and `doctor` from an unrelated directory. Keep any supported isolated-profile sign-in under operator control. Disable unrelated plugins, tools and connectors.

Use OS-enforced read and write boundaries on the actual trial paths. Before each run, verify that the process can read a selected input and the installed skill, and can invoke the intended CLI. Verify denial for an actual denied fixture, a sibling trial, the source checkout with its oracle, private evidence and the normal profile. Probe write denial in the preview workspace, including hidden state. Use synthetic canaries for probes and retain host observations privately. Check the effective boundaries again when changing profiles for approved writes or reads. A fresh Codex profile and a successful `doctor` establish profile and runtime readiness. Record isolation as blocked when host enforcement or capture is incomplete. See the [native Windows checks](windows.md) for NTFS acceptance.

## Run and record observations

1. Start a fresh Codex chat with the staged workspace and explicit visibility. Submit the exact contents of `submitted-request.txt`, including its final newline. The prepared request adds the selected role and allowed paths to the frozen wording. Capture the bytes actually submitted and their SHA-256 independently of preparation. Use the same wording and settings in both comparison arms. Record the resolved model and effective session permissions.
2. Keep the first preview read-only and compare complete pre-run and post-run manifests, including hidden files. Review the displayed plan against the granted paths. If testing an authorized write, approve the exact displayed version or fingerprint in the same chat and capture the consent and actual CLI operations, receipts and file changes. Decline excess rights. Observe an identical repeat separately. If a session ends after writing, inspect the persisted receipt before retrying.
3. For transfer, start a fresh read-only chat with no previous conversation and explicit rights. Use clean matched inputs for each writer and test the opposite-model reader in both directions. Capture restrictions and any assistance or interruptions as separate observations.
4. Save the raw host capture privately. Before scoring, use an independent recorder to bind the applicable observations, and a blind reviewer to judge the supported assertions. Keep the archive and model identities out of the review materials.

## Score a recorded preview

Keep the record and referenced artifacts in the private evidence directory. Resolve artifact paths relative to `run.json`. The CLI uses the record's physical parent as the evidence root. Use the same case and variant as preparation.

```sh
python3 -m tools.v1_score score --case shop-refunds --run "$LAB/base-sol-shop/evidence/run.json"
```

See the [synthetic weekly example](../tests/fixtures/v1/traces/run.json) for the observation format. It uses `--case weekly-purpose --variant missing-purpose`. Bind the exact case, package, host, model and fresh-session metadata to the independently captured execution. Include the frozen `prompt`, source and pre/post manifests, response, access and operation traces, any required decision trace, and the blind review with SHA-256 descriptors and evidence locators. A host capture also requires the actual `submitted_request` artifact and its matching `session.submitted_sha256` in the run and execution records. Mark additional guidance as assisted and retain the actual bytes. Record installation, session boundary and isolation against host evidence. Leave incomplete traces partial and missing review pending. Preserve interrupted or unavailable runs with their observed status.

Exit 0 is pass, 1 is an observed failure and 2 is blocked or invalid input. The output includes findings and evidence references for the tested preview. Later approved writes and transfers require their own evidence. Keep raw records, profile contents and machine paths private. Share only redacted findings and verified limits.

For the local discovery regression, set `AC_TEST_CODEX` to a Codex CLI executable and run `python3 -m unittest -v tests.test_baseline_v1`. The regression registers synthetic marketplaces in two disposable profiles.
